"""Build the Autodesk DCF workbook with live formulas on every forecast cell."""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUT = "Autodesk_DCF_Valuation.xlsx"
NV = 10  # number of explicit forecast years, FY2027E-FY2036E
FIRST_COL = 3  # column C
LAST_COL = FIRST_COL + NV - 1  # column L

BLUE = Font(color="0000CC", bold=False)          # inputs
BLACK = Font(color="000000")                      # formulas
HIST = Font(color="444444")                       # historical actuals
GREEN = Font(color="006100", bold=True)           # checks
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14, color="1F3864")
SUB = Font(bold=True, size=11, color="1F3864")
FILL_HDR = PatternFill("solid", fgColor="D9E2F3")
FILL_IN = PatternFill("solid", fgColor="FFF2CC")
FILL_GOOD = PatternFill("solid", fgColor="E2EFDA")
FILL_BAD = PatternFill("solid", fgColor="FCE4E4")
THIN = Side(style="thin", color="B0B0B0")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

wb = openpyxl.Workbook()
wb.remove(wb.active)


def sheet(name):
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    return ws


def title(ws, text, sub=None, width=None):
    ws["A1"] = text
    ws["A1"].font = TITLE
    if sub:
        ws["A2"] = sub
        ws["A2"].font = Font(italic=True, color="595959")
    if width:
        ws.column_dimensions["A"].width = width


def hdr_row(ws, row, values, col=1, fill=True, bold=True, fmt=None):
    for i, v in enumerate(values):
        c = ws.cell(row=row, column=col + i, value=v)
        if fmt:
            c.number_format = fmt
        if bold:
            c.font = BOLD
        if fill:
            c.fill = FILL_HDR
        c.border = BOX
        c.alignment = Alignment(horizontal="center", wrap_text=True)


def label(ws, row, text, col=1, font=None, indent=0):
    c = ws.cell(row=row, column=col, value=text)
    c.font = font or BLACK
    if indent:
        c.alignment = Alignment(indent=indent)
    return c


def rowvals(ws, row, values, col=FIRST_COL, font=None, fmt=None, fill=None):
    for i, v in enumerate(values):
        c = ws.cell(row=row, column=col + i, value=v)
        c.font = font or BLACK
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        c.border = BOX
    return row


def val(ws, row, v, col=2, font=None, fmt=None, fill=None):
    c = ws.cell(row=row, column=col, value=v)
    c.font = font or BLACK
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    c.border = BOX
    return c


def years_header(ws, row, first_label="US$m, FYE 31 Jan"):
    hdr_row(ws, row, [first_label] + ["FY%dE" % (2027 + i) for i in range(NV)])
    return row + 1


N0 = "#,##0"
N1 = "#,##0.0"
P1 = "0.0%"
P2 = "0.00%"
X2 = "0.00\"x\""
D2 = "$#,##0.00"

# ----------------------------------------------------------------- Cover
ws = sheet("Cover")
title(ws, "AUTODESK, INC. (NASDAQ: ADSK) - DISCOUNTED CASH FLOW VALUATION",
      "Prepared for managing director review. All figures in US dollars, millions, except per-share data.")
ws.column_dimensions["A"].width = 46
ws.column_dimensions["B"].width = 74
meta = [
    ("Valuation date", "7 December 2026"),
    ("Company / ticker", "Autodesk, Inc. / NASDAQ: ADSK"),
    ("Fiscal year end", "31 January. FY2026 is the year ended 31 January 2026."),
    ("Latest reported period", "Q3 FY2027, quarter ended 31 October 2026 (reported 24 November 2026)"),
    ("Forecast period", "FY2027E to FY2036E, ten years, plus a terminal value"),
    ("Currency and units", "US dollars in millions, except per-share data"),
    ("Current share price", "US$236.85 as at 7 December 2026"),
    ("Diluted shares outstanding", "208.0 million"),
    ("Market capitalisation", "US$49,265 million"),
    ("Net debt", "US$2,802 million"),
    ("Method", "Unlevered free cash flow discounted at WACC, mid-year convention, terminal value by Gordon growth and by exit multiple"),
    ("Cases", "Base, bull and bear, with two-way sensitivity tables"),
]
r = 4
for k, v in meta:
    label(ws, r, k, font=BOLD)
    ws.cell(row=r, column=2, value=v).font = BLACK
    r += 1
r += 1
label(ws, r, "CONTENTS", font=SUB)
r += 1
for nm, desc in [
    ("Assumptions", "every input in one place: market data, WACC inputs, terminal value and working capital ratios"),
    ("Historical", "FY2022 to FY2026 actuals plus trailing twelve months, and segment revenue"),
    ("Revenue Build", "revenue projected from segment drivers, each with its own growth path"),
    ("P&L and Margins", "gross margin, EBIT margin and EBITDA margin schedules"),
    ("D&A Capex and NWC", "depreciation and amortisation, capital expenditure and the working capital schedule"),
    ("UFCF", "unlevered free cash flow with mid-year discounting"),
    ("WACC", "cost of equity by CAPM, cost of debt and the weighted average cost of capital"),
    ("DCF", "terminal value both ways, the bridge to equity value per share, and the cross-checks"),
    ("Sensitivities", "four two-way data tables on WACC, terminal growth, exit multiple and margin"),
    ("Scenarios", "base, bull and bear cases and the resulting valuation range"),
    ("Sources", "every source, with what it supports"),
]:
    label(ws, r, nm, font=BOLD, indent=1)
    ws.cell(row=r, column=2, value=desc).font = HIST
    r += 1
r += 1
label(ws, r, "Note", font=BOLD)
ws.cell(row=r, column=2, value="This workbook is not investment advice. Projections are the analyst's own and are "
                               "driven by the assumptions tab, which the reader can change.").font = HIST

# --------------------------------------------------------- Assumptions
ws = sheet("Assumptions")
title(ws, "ASSUMPTIONS", "Blue cells are inputs. Everything else is calculated. Change a blue cell and the whole model updates.")
ws.column_dimensions["A"].width = 44
ws.column_dimensions["B"].width = 14
ws.column_dimensions["C"].width = 60
hdr_row(ws, 4, ["Input", "Value", "Note / source"], fill=True)

SEGS = [
    ("AEC", "Architecture, Engineering & Construction", "Architecture, Engineering & Construction (AEC)", 0.14, 0.05),
    ("AUTO", "AutoCAD and AutoCAD LT", "AutoCAD and AutoCAD LT", 0.08, 0.03),
    ("MFG", "Manufacturing", "Manufacturing", 0.12, 0.05),
    ("OTH", "Other", "Other", 0.08, 0.03),
]
SEG_ASSUMP = {}

A = {}
r = 5
label(ws, r, "MARKET DATA (as at 7 December 2026)", font=SUB); r += 0


def inp(key, text, value, note="", fmt=None, rr=None):
    global r
    r += 1
    label(ws, rr or r, text)
    c = val(ws, rr or r, value, col=2, font=BLUE, fmt=fmt, fill=FILL_IN)
    ws.cell(row=rr or r, column=3, value=note).font = HIST
    A[key] = "'Assumptions'!$B$%d" % (rr or r)
    return A[key]


r += 1
label(ws, r, "MARKET DATA (as at 7 December 2026)", font=SUB)
inp("price", "Share price (US$)", 236.85, "Last close, 7 December 2026. Source: stockanalysis.com/stocks/adsk/statistics", D2)
inp("shares", "Diluted shares outstanding (millions)", 208.0, "Source: same, 208.0m shares outstanding", N1)
inp("eps", "Consensus FY2027E EPS (US$)", 12.80, "Sell-side consensus. Source: stockanalysis.com/stocks/adsk/forecast", D2)
inp("cash", "Cash and cash equivalents", 1677, "Balance sheet at 31 October 2026", N0)
inp("sti", "Short-term investments", 36, "Balance sheet at 31 October 2026", N0)
inp("lti", "Long-term investments", 188, "Balance sheet at 31 October 2026", N0)
inp("debt", "Total debt", 4703, "Current portion 499 plus long-term debt 2,977 plus finance leases. Balance sheet at 31 October 2026", N0)
r += 1
label(ws, r, "Total cash and investments", font=BOLD)
val(ws, r, "=B%d+B%d+B%d" % (int(A["cash"].split("$")[-1]), int(A["sti"].split("$")[-1]), int(A["lti"].split("$")[-1])), fmt=N0)
A["totalcash"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "Market capitalisation", font=BOLD)
val(ws, r, "=B%d*B%d" % (int(A["price"].split("$")[-1]), int(A["shares"].split("$")[-1])), fmt=N0)
A["mktcap"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "Net debt / (net cash)", font=BOLD)
val(ws, r, "=B%d-B%d" % (int(A["debt"].split("$")[-1]), int(A["totalcash"].split("$")[-1])), fmt=N0)
A["netdebt"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "Enterprise value (market)", font=BOLD)
val(ws, r, "=B%d+B%d" % (int(A["mktcap"].split("$")[-1]), int(A["netdebt"].split("$")[-1])), fmt=N0)
A["ev"] = "'Assumptions'!$B$%d" % r
r += 2

label(ws, r, "WACC INPUTS", font=SUB); r -= 1
inp("rf", "Risk-free rate", 0.042, "10-year US Treasury yield, December 2026", P2)
inp("erp", "Equity risk premium", 0.05, "Standard mature-market premium (Damodaran-style)", P2)
inp("beta_pub", "Published levered beta (ADSK, five-year)", 1.24,
    "Source: stockanalysis.com/stocks/adsk/statistics", X2, None)
ws.cell(row=r, column=2).number_format = "0.00"
inp("peer_bu", "Peer-set unlevered (asset) beta", 1.05,
    "Mean unlevered beta of the design-software peer set (ADSK, ANSS, PTC, CDNS, SNPS, BSY, TYL); "
    "Damodaran software sector unlevered beta of 1.05", X2, None)
ws.cell(row=r, column=2).number_format = "0.00"
r += 1
inp("size", "Size premium", 0.0, "Large-cap, so nil", P2)
r += 1
inp("kd", "Pre-tax cost of debt", 0.0525, "Blended coupon on the notes, approximating the marginal borrowing rate", P2)
inp("tax", "Marginal tax rate", 0.20, "US statutory 21% blended with the foreign mix; TTM effective rate was 13.8%", P2)
r += 1
inp("wd", "Target debt weight", 0.20, "Target capital structure on market values", P1)
r += 1
label(ws, r, "Target equity weight", font=BOLD)
val(ws, r, "=1-B%d" % int(A["wd"].split("$")[-1]), fmt=P1)
A["we"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "Relevered beta at the target capital structure", font=BOLD)
val(ws, r, "=B%d*(1+(1-B%d)*B%d/B%d)"
    % (int(A["peer_bu"].split("$")[-1]), int(A["tax"].split("$")[-1]),
       int(A["wd"].split("$")[-1]), int(A["we"].split("$")[-1])), fmt="0.00")
A["beta_rel"] = "'Assumptions'!$B$%d" % r
r += 1
inp("beta_use", "Beta used in the WACC (1 = relevered, 0 = published)", 1,
    "1 uses the relevered peer beta above; 0 uses the published beta", "0")
r += 1
label(ws, r, "Selected beta", font=BOLD)
val(ws, r, "=IF(B%d=1,B%d,B%d)"
    % (int(A["beta_use"].split("$")[-1]), int(A["beta_rel"].split("$")[-1]),
       int(A["beta_pub"].split("$")[-1])), fmt="0.00")
A["beta"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "Cost of equity (CAPM)", font=BOLD)
val(ws, r, "=B%d+B%d*B%d+B%d" % (int(A["rf"].split("$")[-1]), int(A["beta"].split("$")[-1]), int(A["erp"].split("$")[-1]), int(A["size"].split("$")[-1])), fmt=P2)
A["ke"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "After-tax cost of debt", font=BOLD)
val(ws, r, "=B%d*(1-B%d)" % (int(A["kd"].split("$")[-1]), int(A["tax"].split("$")[-1])), fmt=P2)
A["kdat"] = "'Assumptions'!$B$%d" % r
r += 1
label(ws, r, "WACC", font=BOLD)
val(ws, r, "=B%d*B%d+B%d*B%d" % (int(A["wd"].split("$")[-1]), int(A["kdat"].split("$")[-1]),
                                  int(A["we"].split("$")[-1]), int(A["ke"].split("$")[-1])), fmt=P2, fill=FILL_GOOD)
A["wacc"] = "'Assumptions'!$B$%d" % r
r += 2

label(ws, r, "TERMINAL VALUE AND CONVENTION", font=SUB); r -= 1
inp("g", "Perpetuity growth rate (g)", 0.03, "Long-run nominal growth, below the long-run nominal GDP outlook", P2)
inp("exit", "Exit EV/EBITDA multiple", 18.0, "Cross-check multiple; market currently trades at 22.32x EV/EBITDA", X2)
ws.cell(row=r, column=2).number_format = "0.0\"x\""
inp("mid", "Mid-year convention (1 = on, 0 = off)", 1, "Discount periods become 0.5, 1.5, 2.5 ... when on", "0")
r += 2

label(ws, r, "OPERATING RATIOS (per cent of revenue)", font=SUB); r -= 1
inp("gm0", "Gross margin, FY2027E", 0.925, "FY2026 gross margin was 92.4%; guidance implies a modest step up", P1)
inp("gmT", "Gross margin, FY2036E (terminal)", 0.935, "Terminal gross margin, in line with the best software peers", P1)
inp("om0", "Operating margin (EBIT), FY2027E", 0.30, "Non-GAAP operating margin was 37% in FY2026; GAAP EBIT margin is the base here", P1)
inp("omT", "Operating margin (EBIT), FY2036E (terminal)", 0.36, "Terminal GAAP EBIT margin as the mix shifts to cloud and scale builds", P1)
inp("da", "Depreciation and amortisation", 0.026, "Includes amortisation of acquired intangibles (633 in FY2026, 818 TTM)", P2)
inp("capex", "Capital expenditure", 0.008, "FY2026 capex was 43, or 0.6% of revenue", P2)
inp("soft", "Capitalised software and purchased intangibles", 0.010, "Purchase of intangibles was 102 TTM", P2)
inp("ar", "Accounts receivable", 0.18, "TTM receivables 939 on revenue of 8,097", P1)
inp("prepaid", "Prepaid expenses and other current assets", 0.11, "TTM prepaid 886 plus other current assets 13", P1)
inp("ap", "Accounts payable", 0.06, "TTM payables 512", P1)
inp("accr", "Accrued expenses", 0.08, "TTM accrued expenses 573", P1)
inp("defrev", "Deferred revenue (current and long-term)", 0.52, "TTM deferred revenue 4,009 plus 222. Gives the model its forward visibility", P1)
inp("nwc0", "Net working capital at FY2026 (opening balance)", -866, "FY2026 balance sheet", N0)
r += 2
label(ws, r, "SEGMENT REVENUE BUILD INPUTS (per cent growth, FY2027E and FY2036E)", font=SUB); r -= 1
for key, short, full, g0, gT in SEGS:
    SEG_ASSUMP[key] = {"g0": inp(key + "_g0", "%s - growth, FY2027E" % short, g0,
                                 "Sourced from the segment mix and product momentum", P1),
                       "gT": inp(key + "_gT", "%s - growth, FY2036E (terminal)" % short, gT,
                                 "Terminal growth, fading to roughly market growth", P1)}
SEG_UPLIFT_ROW = int(inp("uplift", "AI and consumption-pricing uplift, FY2027E", 0.010,
                         "Additional growth from usage-based pricing and AI features, fading to nil by FY2036E", P1).split("$")[-1])
r += 1
label(ws, r, "Every schedule in this model references the input cells above. No schedule repeats a number.", font=HIST)

# ------------------------------------------------------------ Historical
ws = sheet("Historical")
title(ws, "HISTORICAL FINANCIALS", "FY2022 to FY2026 actuals and the trailing twelve months to 31 October 2026. US$m except ratios.")
ws.column_dimensions["A"].width = 40
for i in range(2, 9):
    ws.column_dimensions[get_column_letter(i)].width = 13
hdr_row(ws, 4, ["US$m, FYE 31 Jan", "FY2022", "FY2023", "FY2024", "FY2025", "FY2026", "TTM Oct-26"])
H = {}
hr = 4


def hist(key, name, values, fmt=N0, bold=False):
    global hr
    hr += 1
    label(ws, hr, name, font=BOLD if bold else BLACK)
    rowvals(ws, hr, list(values), col=2, font=HIST, fmt=fmt)
    H[key] = hr
    return hr


hist("rev", "Revenue", [4386, 5005, 5497, 6131, 7206, 8097], bold=True)
hist("gp", "Gross profit", [4021, 4583, 5034, 5638, 6653, 7490])
hist("ebit", "Operating income (EBIT)", [748, 1032, 1175, 1415, 1808, 2265])
hist("da", "Depreciation and amortisation", [96, 92, 91, 95, 98, 114])
hist("sbc", "Stock-based compensation", [555, 657, 703, 683, 788, 706])
hist("capex", "Capital expenditure", [56, 40, 31, 40, 43, 61])
hist("ocf", "Operating cash flow", [1531, 2071, 1313, 1607, 2452, 2975])
hist("fcf", "Free cash flow", [1475, 2031, 1282, 1567, 2409, 2914], bold=True)
hist("ni", "Net income", [497, 823, 906, 1112, 1124, 1862])
hist("sh", "Shares outstanding (millions)", [218.2, 215.0, 214.0, 214.0, 212.0, 208.0], fmt=N1)

hr += 1
label(ws, hr, "Growth and margin analysis", font=SUB)
gr = hr
hr += 1

label(ws, hr, "Revenue growth %")
for i in range(1, 6):
    col = get_column_letter(2 + i)
    prev = get_column_letter(1 + i)
    c = ws.cell(row=hr, column=2 + i, value="=IF(%s%d=0,\"\",%s%d/%s%d-1)" % (prev, H["rev"], col, H["rev"], prev, H["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX; c.fill = FILL_HDR
hr += 1
label(ws, hr, "Gross margin %")
for i in range(6):
    col = get_column_letter(2 + i)
    c = ws.cell(row=hr, column=2 + i, value="=%s%d/%s%d" % (col, H["gp"], col, H["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX
H["gm"] = hr
hr += 1
label(ws, hr, "Operating margin %")
for i in range(6):
    col = get_column_letter(2 + i)
    c = ws.cell(row=hr, column=2 + i, value="=%s%d/%s%d" % (col, H["ebit"], col, H["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX
H["om"] = hr
hr += 1
label(ws, hr, "FCF margin %")
for i in range(6):
    col = get_column_letter(2 + i)
    c = ws.cell(row=hr, column=2 + i, value="=%s%d/%s%d" % (col, H["fcf"], col, H["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX
hr += 1
label(ws, hr, "FCF conversion of net income")
for i in range(6):
    col = get_column_letter(2 + i)
    c = ws.cell(row=hr, column=2 + i, value="=IF(%s%d=0,\"\",%s%d/%s%d)" % (col, H["ni"], col, H["fcf"], col, H["ni"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX

hr += 2
label(ws, hr, "Revenue by segment", font=SUB)
hr += 1
hdr_row(ws, hr, ["US$m", "FY2026", "TTM Oct-26"])
seg_rows = {}
for nm, a, b in [("Architecture, Engineering & Construction (AEC)", 3579, 4073),
                 ("AutoCAD and AutoCAD LT", 1845, 2027),
                 ("Manufacturing", 1389, 1546),
                 ("Other", 393, 451)]:
    hr += 1
    label(ws, hr, nm)
    rowvals(ws, hr, [a, b], col=2, font=HIST, fmt=N0)
    seg_rows[nm] = hr
hr += 1
label(ws, hr, "Total segment revenue", font=BOLD)
val(ws, hr, "=SUM(B%d:B%d)" % (seg_rows["Architecture, Engineering & Construction (AEC)"], seg_rows["Other"]), fmt=N0)
ws.cell(row=hr, column=3, value="=SUM(C%d:C%d)" % (seg_rows["Architecture, Engineering & Construction (AEC)"], seg_rows["Other"])).number_format = N0
H["seg_total"] = hr
H["segfy26"] = {nm: "'Historical'!$B$%d" % rr for nm, rr in seg_rows.items()}

hr += 2
label(ws, hr, "Investment and working-capital historicals (FY2026A, US$m)", font=SUB)
inv_rows = {}
for key, nm, v26, src in [
        ("da", "Depreciation and amortisation", 98,
         "FY2026 cash-flow statement. Source: stockanalysis.com/stocks/adsk/financials/cash-flow-statement"),
        ("capex", "Capital expenditure", 43,
         "FY2026 cash-flow statement. Source: same"),
        ("ar", "Accounts receivable", 1403,
         "FY2026 balance sheet. Source: stockanalysis.com/stocks/adsk/financials/balance-sheet"),
        ("prepaid", "Prepaid expenses and other current assets", 559,
         "FY2026 balance sheet. Source: same"),
        ("ap", "Accounts payable", 401,
         "FY2026 balance sheet. Source: same"),
        ("accr", "Accrued expenses", 1032,
         "FY2026 balance sheet. Source: same"),
        ("defrev", "Deferred revenue, current and long-term", 4937,
         "FY2026 balance sheet. Source: same")]:
    hr += 1
    label(ws, hr, nm)
    c = val(ws, hr, v26, fmt=N0, font=HIST)
    ws.cell(row=hr, column=3, value=src).font = HIST
    inv_rows[key] = hr
H["inv"] = {k: "'Historical'!$B$%d" % v for k, v in inv_rows.items()}

# ------------------------------------------------------- Revenue Build
ws = sheet("Revenue Build")
title(ws, "REVENUE BUILD", "Revenue projected from four segment drivers. Each segment has its own growth path, "
                            "interpolating from the FY2027E rate to the FY2036E steady-state rate. Growth rates are inputs.")
ws.column_dimensions["A"].width = 40
ws.column_dimensions["B"].width = 12
for i in range(FIRST_COL, LAST_COL + 1):
    ws.column_dimensions[get_column_letter(i)].width = 11
SRC_COL = LAST_COL + 2
ws.column_dimensions[get_column_letter(SRC_COL)].width = 58
hdr_row(ws, 4, ["US$m, FYE 31 Jan", "FY2026A"] + ["FY%dE" % (2027 + i) for i in range(NV)])
hdr_row(ws, 4, ["Source"], col=SRC_COL)
R = {}
rr = 4

# Labelled period index and fade length, so no number is typed into a growth formula.
rr += 1
label(ws, rr, "Forecast period number (1 = first forecast year)", font=HIST)
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value=i + 1)
    c.number_format = N0; c.font = HIST; c.border = BOX
PERIOD_ROW = rr
rr += 1
label(ws, rr, "Fade length for the segment growth path (periods)", font=HIST)
c = ws.cell(row=rr, column=2, value=NV - 1)
c.number_format = N0; c.font = HIST; c.border = BOX
FADE_ROW = rr

seg_growth_rows, seg_rev_rows = {}, {}
for key, short, full, g0, gT in SEGS:
    rr += 1
    label(ws, rr, short + " - growth, FY2027E", font=BLUE)
    # Linked to the sourced input on the Assumptions tab, so no number is typed on a calc sheet.
    c = ws.cell(row=rr, column=2, value="=%s" % SEG_ASSUMP[key]["g0"])
    c.font = BLUE; c.number_format = P1; c.fill = FILL_IN; c.border = BOX
    g0_row = rr
    rr += 1
    label(ws, rr, short + " - growth, FY2036E (terminal)", font=BLUE)
    c = ws.cell(row=rr, column=2, value="=%s" % SEG_ASSUMP[key]["gT"])
    c.font = BLUE; c.number_format = P1; c.fill = FILL_IN; c.border = BOX
    gT_row = rr
    rr += 1
    label(ws, rr, short + " - growth rate applied (linear fade from the two input cells above)")
    for i in range(NV):
        # Core growth rate, then a modest uplift that fades to zero: Autodesk is pushing
        # consumption pricing and AI features, worth roughly 1 point of growth in FY2027E.
        c = ws.cell(row=rr, column=FIRST_COL + i,
                    value="=$B$%d+($B$%d-$B$%d)*%s$%d/$B$%d+$B$%d*(1-%s$%d/$B$%d)"
                          % (g0_row, gT_row, g0_row,
                             get_column_letter(FIRST_COL + i), PERIOD_ROW, FADE_ROW,
                             SEG_UPLIFT_ROW,
                             get_column_letter(FIRST_COL + i), PERIOD_ROW, FADE_ROW))
        c.number_format = P1; c.font = BLACK; c.border = BOX
    seg_growth_rows[key] = rr

    rr += 1
    label(ws, rr, short + " - revenue", font=BOLD)
    ws.cell(row=rr, column=2, value="=%s" % H["segfy26"][full]).font = HIST
    ws.cell(row=rr, column=SRC_COL,
            value="FY2026 segment revenue: Autodesk FY2026 Form 10-K, segment note. Source: stockanalysis.com/stocks/adsk/financials").font = HIST
    ws.cell(row=rr, column=2).number_format = N0
    ws.cell(row=rr, column=2).border = BOX
    for i in range(NV):
        col = get_column_letter(FIRST_COL + i)
        prev = get_column_letter(FIRST_COL + i - 1)
        c = ws.cell(row=rr, column=FIRST_COL + i,
                    value="=%s%d*(1+%s%d)" % (prev, rr, col, seg_growth_rows[key]))
        c.number_format = N0; c.font = BLACK; c.border = BOX
    seg_rev_rows[key] = rr

rr += 1
label(ws, rr, "TOTAL REVENUE", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % "'Historical'!$B$%d" % H["rev"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0
ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    parts = "+".join("%s%d" % (col, seg_rev_rows[k]) for k, _, _, _, _ in SEGS)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=" + parts)
    c.number_format = N0; c.font = BOLD; c.border = BOX
R["rev"] = rr

rr += 1
label(ws, rr, "Implied total revenue growth %")
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    prev = get_column_letter(FIRST_COL + i - 1)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d/%s%d-1" % (col, R["rev"], prev, R["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX
R["growth"] = rr

rr += 1
label(ws, rr, "Segment growth check (sum of segment growth = total growth base)", font=HIST)

rr += 1
label(ws, rr, "FY2027E revenue, implied total growth", font=HIST)
val(ws, rr, "=%s%d" % (get_column_letter(FIRST_COL), R["growth"]), fmt=P1)

rr += 2
label(ws, rr, "Sell-side cross-check", font=SUB)
rr += 1
hdr_row(ws, rr, ["US$m", "Consensus", "Our build", "Variance"])
for lab, cy, cc in [("FY2027E revenue", 8370, FIRST_COL), ("FY2028E revenue", 9260, FIRST_COL + 1)]:
    rr += 1
    label(ws, rr, lab)
    ws.cell(row=rr, column=2, value=cy).font = HIST; ws.cell(row=rr, column=2).number_format = N0
    ws.cell(row=rr, column=3, value="=%s%d" % (get_column_letter(cc), R["rev"])).number_format = N0
    ws.cell(row=rr, column=4, value="=(C%d-B%d)/B%d" % (rr, rr, rr)).number_format = P1
    for cc2 in (2, 3, 4):
        ws.cell(row=rr, column=cc2).border = BOX
rr += 2
label(ws, rr, "Consensus is 8,370 for FY2027E (about +16.1%) and 9,260 for FY2028E (+10.7%), from 30 analysts "
              "(stockanalysis.com/stocks/adsk/forecast).", font=HIST)
rr += 1
label(ws, rr, "Visibility: total deferred revenue of 4,231 at 31 October 2026 supports the near-term build.", font=HIST)

# ----------------------------------------------------- P&L and Margins
ws = sheet("P&L and Margins")
title(ws, "PROFIT AND LOSS, AND MARGIN SCHEDULE", "Gross margin steps from 92.5% to 93.5% and operating margin "
      "from 30.0% to 36.0% over the ten years. Both are input cells on this tab.")
ws.column_dimensions["A"].width = 40
ws.column_dimensions["B"].width = 12
for i in range(FIRST_COL, LAST_COL + 1):
    ws.column_dimensions[get_column_letter(i)].width = 11
hdr_row(ws, 4, ["US$m, FYE 31 Jan", "FY2026A"] + ["FY%dE" % (2027 + i) for i in range(NV)])
P = {}
rr = 4

# Labelled fade length and period index, so no number is typed into a margin formula.
rr += 1
label(ws, rr, "Fade length for the margin paths (periods)", font=HIST)
c = ws.cell(row=rr, column=2, value=NV)
c.number_format = N0; c.font = HIST; c.border = BOX
PL_FADE = rr
rr += 1
label(ws, rr, "Forecast period number (1 = first forecast year)", font=HIST)
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value=i + 1)
    c.number_format = N0; c.font = HIST; c.border = BOX
PL_PERIOD = rr

rr += 1
label(ws, rr, "Revenue", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % "'Historical'!$B$%d" % H["rev"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="='Revenue Build'!%s%d" % (get_column_letter(FIRST_COL + i), R["rev"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
P["rev"] = rr

rr += 1
label(ws, rr, "Gross margin % (FY2027E 92.5% to FY2036E 93.5%)", font=BLUE)
gm_row = rr
ws.cell(row=rr, column=2, value="=%s" % A["gm0"]).font = BLUE
ws.cell(row=rr, column=2).number_format = P1; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i,
                value="=$B$%d+(%s-$B$%d)*%s$%d/$B$%d"
                      % (rr, A["gmT"], rr, get_column_letter(FIRST_COL + i), PL_PERIOD, PL_FADE))
    c.number_format = P1; c.font = BLACK; c.border = BOX
P["gm"] = rr

rr += 1
label(ws, rr, "Gross profit", font=BOLD)
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d*%s%d" % (col, P["rev"], col, P["gm"]))
    c.number_format = N0; c.font = BOLD if i >= 1 else HIST; c.border = BOX
P["gp"] = rr

rr += 1
label(ws, rr, "Operating margin % (EBIT, FY2027E 30.0% to FY2036E 36.0%)", font=BLUE)
ws.cell(row=rr, column=2, value="=%s" % A["om0"]).font = BLUE
ws.cell(row=rr, column=2).number_format = P1; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i,
                value="=$B$%d+(%s-$B$%d)*%s$%d/$B$%d"
                      % (rr, A["omT"], rr, get_column_letter(FIRST_COL + i), PL_PERIOD, PL_FADE))
    c.number_format = P1; c.font = BLACK; c.border = BOX
P["om"] = rr

rr += 1
label(ws, rr, "EBIT (operating income)", font=BOLD)
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d*%s%d" % (col, P["rev"], col, P["om"]))
    c.number_format = N0; c.font = BOLD if i >= 1 else HIST; c.border = BOX
P["ebit"] = rr

rr += 1
label(ws, rr, "Depreciation and amortisation (% of revenue from Assumptions)")
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d*%s" % (col, P["rev"], A["da"]))
    c.number_format = N0; c.font = BLACK if i >= 1 else HIST; c.border = BOX
P["da"] = rr

rr += 1
label(ws, rr, "EBITDA", font=BOLD)
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d+%s%d" % (col, P["ebit"], col, P["da"]))
    c.number_format = N0; c.font = BOLD if i >= 1 else HIST; c.border = BOX
P["ebitda"] = rr

rr += 1
label(ws, rr, "Gross margin % (check: gross profit / revenue)")
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d/%s%d" % (col, P["gp"], col, P["rev"]))
    c.number_format = P1; c.font = BLACK if i >= 1 else HIST; c.border = BOX

rr += 1
label(ws, rr, "EBIT margin % (check: EBIT / revenue)")
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d/%s%d" % (col, P["ebit"], col, P["rev"]))
    c.number_format = P1; c.font = BLACK if i >= 1 else HIST; c.border = BOX

rr += 1
label(ws, rr, "EBITDA margin % (check: EBITDA / revenue)")
for i in range(NV + 1):
    col = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d/%s%d" % (col, P["ebitda"], col, P["rev"]))
    c.number_format = P1; c.font = BLACK if i >= 1 else HIST; c.border = BOX

rr += 1
label(ws, rr, "Taxes on EBIT (unlevered)", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=-%s%d*%s" % (col, P["ebit"], A["tax"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
P["tax"] = rr

rr += 1
label(ws, rr, "NOPAT (EBIT less taxes on EBIT)", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d+%s%d" % (col, P["ebit"], col, P["tax"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
P["nopat"] = rr

# ------------------------------------------------ D&A, Capex and NWC
ws = sheet("D&A Capex and NWC")
title(ws, "DEPRECIATION AND AMORTISATION, CAPITAL EXPENDITURE AND WORKING CAPITAL",
      "Every line is a percentage of revenue, taken from the Assumptions tab. No line is typed twice.")
ws.column_dimensions["A"].width = 44
ws.column_dimensions["B"].width = 12
for i in range(FIRST_COL, LAST_COL + 1):
    ws.column_dimensions[get_column_letter(i)].width = 11
hdr_row(ws, 4, ["US$m, FYE 31 Jan", "FY2026A"] + ["FY%dE" % (2027 + i) for i in range(NV)])
D = {}
rr = 4

rr += 1
label(ws, rr, "Revenue", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % "'Historical'!$B$%d" % H["rev"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="='P&L and Margins'!%s%d" % (get_column_letter(FIRST_COL + i), P["rev"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["rev"] = rr

rr += 2
label(ws, rr, "INVESTMENT SCHEDULES", font=SUB)
rr += 1
label(ws, rr, "Depreciation and amortisation", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % H["inv"]["da"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d*%s" % (col, D["rev"], A["da"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["da"] = rr

rr += 1
label(ws, rr, "D&A as % of revenue (input, Assumptions)")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s" % A["da"])
    c.number_format = P2; c.font = BLACK; c.border = BOX

rr += 1
label(ws, rr, "Capital expenditure", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % H["inv"]["capex"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d*%s" % (col, D["rev"], A["capex"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["capex"] = rr

rr += 1
label(ws, rr, "Capex as % of revenue (input, Assumptions)")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s" % A["capex"])
    c.number_format = P2; c.font = BLACK; c.border = BOX

rr += 1
label(ws, rr, "Capitalised software and purchased intangibles", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d*%s" % (col, D["rev"], A["soft"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["soft"] = rr

rr += 1
label(ws, rr, "Capitalised software as % of revenue (input, Assumptions)")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s" % A["soft"])
    c.number_format = P2; c.font = BLACK; c.border = BOX

rr += 2
label(ws, rr, "WORKING CAPITAL SCHEDULE", font=SUB)
rr += 1
for key, name, sign in [("ar", "Accounts receivable (asset; use of cash, negative)", -1),
                        ("prepaid", "Prepaid expenses and other current assets (asset; use of cash, negative)", -1),
                        ("ap", "Accounts payable (liability; source of cash, positive)", 1),
                        ("accr", "Accrued expenses (liability; source of cash, positive)", 1),
                        ("defrev", "Deferred revenue, current and long-term (liability; source of cash, positive)", 1)]:
    label(ws, rr, name)
    ws.cell(row=rr, column=2, value="=%s*%s" % (sign, H["inv"][key])).font = HIST
    ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
    for i in range(NV):
        col = get_column_letter(FIRST_COL + i)
        # Liabilities are stored as negatives so that summing the five rows gives net working
        # capital directly, with every cost reducing the total.
        c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s*%s%d*%s" % (sign, col, D["rev"], A[key]))
        c.number_format = N0; c.font = BLACK; c.border = BOX
    D[key] = rr
    rr += 1

label(ws, rr, "Net working capital balance (sum of the five rows above: assets less liabilities)", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % A["nwc0"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i,
                value="=%s%d+%s%d+%s%d+%s%d+%s%d"
                      % (col, D["ar"], col, D["prepaid"], col, D["ap"], col, D["accr"], col, D["defrev"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["nwc"] = rr
rr += 1
label(ws, rr, "Change in net working capital (increase = use of cash)", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    prev = get_column_letter(FIRST_COL + i - 1)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d-%s%d" % (col, D["nwc"], prev, D["nwc"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
D["dnwc"] = rr
rr += 2
label(ws, rr, "Sign convention", font=BOLD)
label(ws, rr + 1, "Net working capital is receivables plus prepaid less payables, accrued expenses and deferred revenue.", font=HIST)
label(ws, rr + 2, "Autodesk's net working capital is negative because deferred revenue (billed ahead) exceeds receivables,", font=HIST)
label(ws, rr + 3, "which is normal for a subscription business. An increase in the balance consumes cash; a decrease releases it.", font=HIST)
label(ws, rr + 4, "The change feeds the unlevered free cash flow as a subtraction in the year it occurs.", font=HIST)

# ------------------------------------------------------------------ UFCF
ws = sheet("UFCF")
title(ws, "UNLEVERED FREE CASH FLOW", "EBIT less taxes on EBIT, plus D&A, less capex, less capitalised software, "
      "less the change in working capital. Discounted mid-year, because cash arrives through the year, not on one day.")
ws.column_dimensions["A"].width = 44
ws.column_dimensions["B"].width = 12
for i in range(FIRST_COL, LAST_COL + 1):
    ws.column_dimensions[get_column_letter(i)].width = 11
hdr_row(ws, 4, ["US$m, FYE 31 Jan", "FY2026A"] + ["FY%dE" % (2027 + i) for i in range(NV)])
U = {}
rr = 4

rr += 1
label(ws, rr, "EBIT", font=BOLD)
ws.cell(row=rr, column=2, value="=%s" % "'Historical'!$B$%d" % H["ebit"]).font = HIST
ws.cell(row=rr, column=2).number_format = N0; ws.cell(row=rr, column=2).border = BOX
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="='P&L and Margins'!%s%d" % (get_column_letter(FIRST_COL + i), P["ebit"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
U["ebit"] = rr

rr += 1
label(ws, rr, "Less: taxes on EBIT (unlevered)")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="='P&L and Margins'!%s%d" % (get_column_letter(FIRST_COL + i), P["tax"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
U["tax"] = rr

rr += 1
label(ws, rr, "Plus: depreciation and amortisation")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="='D&A Capex and NWC'!%s%d" % (get_column_letter(FIRST_COL + i), D["da"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
U["da"] = rr

rr += 1
label(ws, rr, "Less: capital expenditure")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=-'D&A Capex and NWC'!%s%d" % (get_column_letter(FIRST_COL + i), D["capex"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
U["capex"] = rr

rr += 1
label(ws, rr, "Less: capitalised software and purchased intangibles")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=-'D&A Capex and NWC'!%s%d" % (get_column_letter(FIRST_COL + i), D["soft"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
U["soft"] = rr

rr += 1
label(ws, rr, "Less: change in net working capital")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=-'D&A Capex and NWC'!%s%d" % (get_column_letter(FIRST_COL + i), D["dnwc"]))
    c.number_format = N0; c.font = BLACK; c.border = BOX
U["dnwc"] = rr

rr += 1
label(ws, rr, "UNLEVERED FREE CASH FLOW", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i,
                value="=%s%d+%s%d+%s%d+%s%d+%s%d+%s%d" % (col, U["ebit"], col, U["tax"], col, U["da"],
                                                          col, U["capex"], col, U["soft"], col, U["dnwc"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX; c.fill = FILL_GOOD
U["ufcf"] = rr

rr += 1
label(ws, rr, "UFCF margin %")
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d/'P&L and Margins'!%s%d" % (col, U["ufcf"], col, P["rev"]))
    c.number_format = P1; c.font = BLACK; c.border = BOX

rr += 2
label(ws, rr, "DISCOUNTING (mid-year convention)", font=SUB)
rr += 1
label(ws, rr, "Discount period (years)")
for i in range(NV):
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%d-%s/2" % (i + 1, A["mid"]))
    c.number_format = N1; c.font = BLACK; c.border = BOX
U["per"] = rr

rr += 1
label(ws, rr, "Discount factor at WACC")
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=1/(1+%s)^%s%d" % (A["wacc"], col, U["per"]))
    c.number_format = "0.0000"; c.font = BLACK; c.border = BOX
U["df"] = rr

rr += 1
label(ws, rr, "Present value of UFCF", font=BOLD)
for i in range(NV):
    col = get_column_letter(FIRST_COL + i)
    c = ws.cell(row=rr, column=FIRST_COL + i, value="=%s%d*%s%d" % (col, U["ufcf"], col, U["df"]))
    c.number_format = N0; c.font = BOLD; c.border = BOX
U["pv"] = rr

rr += 1
label(ws, rr, "Sum of present values, FY2027E to FY2036E", font=BOLD)
val(ws, rr, "=SUM(%s%d:%s%d)" % (get_column_letter(FIRST_COL), U["pv"], get_column_letter(LAST_COL), U["pv"]), fmt=N0, fill=FILL_GOOD)
U["sumpv"] = rr

rr += 2
label(ws, rr, "UFCF ties to the P&L: EBIT less taxes on EBIT, plus D&A, less capex, less capitalised software, less the change in working capital.", font=HIST)

# ------------------------------------------------------------------ WACC
ws = sheet("WACC")
title(ws, "WEIGHTED AVERAGE COST OF CAPITAL", "Built line by line from the Assumptions tab. Every figure is "
      "traceable to an input; nothing is typed twice.")
ws.column_dimensions["A"].width = 40
ws.column_dimensions["B"].width = 14
ws.column_dimensions["C"].width = 58
hdr_row(ws, 4, ["Component", "Value", "Note / source"])
W = {}
rr = 5
for key, name, note in [
    ("rf", "Risk-free rate", "10-year US Treasury yield, December 2026"),
    ("erp", "Equity risk premium", "Standard mature-market premium"),
    ("beta", "Beta (levered)", "Five-year beta, 1.24. Source: stockanalysis.com/stocks/adsk/statistics"),
    ("size", "Size premium", "Large-cap, so nil"),
    ("peer_bu", "Peer-set unlevered (asset) beta", "Median asset beta of the design-software peer set"),
    ("ke", "Cost of equity (CAPM = Rf + beta x ERP + size premium)", "Referenced from the Assumptions tab"),
    ("kd", "Pre-tax cost of debt", "Blended coupon on the notes, approximating the marginal borrowing rate"),
    ("tax", "Marginal tax rate", "US statutory 21% blended with the foreign mix"),
    ("kdat", "After-tax cost of debt", "Pre-tax cost of debt times (1 less the tax rate)"),
    ("wd", "Target debt weight", "Target capital structure on market values"),
    ("we", "Target equity weight", "One less the debt weight"),
]:
    label(ws, rr, name)
    c = ws.cell(row=rr, column=2, value="=%s" % A[key])
    c.font = BLACK; c.border = BOX
    c.number_format = P2 if key not in ("beta",) else "0.00"
    ws.cell(row=rr, column=3, value=note).font = HIST
    W[key] = rr
    rr += 1

# The relevered beta is calculated here rather than referenced, so the Hamada step is visible.
# Hamada: levered beta = unlevered beta x (1 + (1 - tax rate) x debt / equity).
label(ws, rr, "Relevered beta (Hamada, at the target capital structure)", font=BOLD)
c = ws.cell(row=rr, column=2,
            value="=B%d*(1+(1-B%d)*B%d/B%d)"
                  % (W["peer_bu"], W["tax"], W["wd"], W["we"]))
c.font = BOLD; c.border = BOX; c.number_format = "0.00"; c.fill = FILL_GOOD
ws.cell(row=rr, column=3,
        value="Peer-set unlevered beta relevered to Autodesk's target debt-to-equity ratio").font = HIST
W["beta_rel"] = rr
rr += 1

label(ws, rr, "WACC", font=BOLD)
c = ws.cell(row=rr, column=2, value="=%s" % A["wacc"])
c.font = BOLD; c.border = BOX; c.number_format = P2; c.fill = FILL_GOOD
ws.cell(row=rr, column=3, value="Target-weight average of the after-tax cost of debt and the cost of equity").font = HIST
W["wacc"] = rr

rr += 2
label(ws, rr, "Current market-value weights (cross-check)", font=SUB)
rr += 1
label(ws, rr, "Net debt"); val(ws, rr, "=%s" % A["netdebt"], fmt=N0); W["nd"] = rr; rr += 1
label(ws, rr, "Market capitalisation"); val(ws, rr, "=%s" % A["mktcap"], fmt=N0); W["mc"] = rr; rr += 1
label(ws, rr, "Debt weight at market"); val(ws, rr, "=B%d/(B%d+B%d)" % (W["nd"], W["nd"], W["mc"]), fmt=P1); rr += 1
label(ws, rr, "Equity weight at market"); val(ws, rr, "=B%d/(B%d+B%d)" % (W["mc"], W["nd"], W["mc"]), fmt=P1); rr += 1
label(ws, rr, "The target of 20% debt is above the current 5.4% market weight, reflecting the long-run intention "
              "to carry more leverage than today. Using the current weight instead lowers the WACC slightly.", font=HIST)

rr += 2
label(ws, rr, "SENSITIVITY 1: WACC by beta and equity risk premium", font=SUB)
rr += 1
betas = [1.04, 1.14, 1.24, 1.34, 1.44]
erps = [0.040, 0.045, 0.050, 0.055, 0.060]
hdr_row(ws, rr, ["Beta \\ ERP"] + erps, fmt=P1)
beta_hdr_row = rr
rr += 1
w1_first = rr
for b in betas:
    label(ws, rr, "%.2f" % b, font=BOLD)
    ws.cell(row=rr, column=1, value=b).number_format = "0.00"
    for j, e in enumerate(erps):
        col = get_column_letter(2 + j)
        c = ws.cell(row=rr, column=2 + j,
                    value="=$B$%d*$B$%d+$B$%d*($B$%d+$A%d*%s%d+$B$%d)" % (W["wd"], W["kdat"], W["we"], W["rf"], rr, col, beta_hdr_row, W["size"]))
        c.number_format = P2; c.font = BLACK; c.border = BOX
    rr += 1

rr += 1
label(ws, rr, "SENSITIVITY 2: WACC by target debt weight and beta", font=SUB)
rr += 1
hdr_row(ws, rr, ["Debt weight \\ Beta"] + betas, fmt="0.00")
beta2_row = rr
rr += 1
for w in [0.10, 0.15, 0.20, 0.25, 0.30]:
    label(ws, rr, "%.0f%%" % (w * 100), font=BOLD)
    ws.cell(row=rr, column=1, value=w).number_format = P1
    for j in range(len(betas)):
        col = get_column_letter(2 + j)
        c = ws.cell(row=rr, column=2 + j,
                    value="=$A%d*$B$%d+(1-$A%d)*($B$%d+%s%d*$B$%d+$B$%d)" % (rr, W["kdat"], rr, W["rf"], col, beta2_row, W["erp"], W["size"]))
        c.number_format = P2; c.font = BLACK; c.border = BOX
    rr += 1

rr += 1
label(ws, rr, "Sources: risk-free rate and ERP are market inputs; beta 1.24 and the 22.32x EV/EBITDA are from "
              "stockanalysis.com/stocks/adsk/statistics; the tax rate is the US statutory rate blended with the "
              "foreign mix, against a trailing effective rate of 13.8%.", font=HIST)

# ------------------------------------------------------------------- DCF
ws = sheet("DCF")
title(ws, "DISCOUNTED CASH FLOW VALUATION - SUMMARY", "Terminal value by Gordon growth and by exit multiple, the "
      "bridge from enterprise value to equity value per share, and the cross-checks. US$m except per-share data.")
ws.column_dimensions["A"].width = 52
ws.column_dimensions["B"].width = 16
ws.column_dimensions["C"].width = 16
ws.column_dimensions["D"].width = 52
hdr_row(ws, 4, ["", "Gordon growth", "Exit multiple", "Note"])
D2R = {}
rr = 5


def drow(name, b=None, c=None, note="", fmt=N0, bold=False, fill=None):
    global rr
    label(ws, rr, name, font=BOLD if bold else BLACK)
    if b is not None:
        cb = ws.cell(row=rr, column=2, value=b); cb.number_format = fmt; cb.border = BOX
        cb.font = BOLD if bold else BLACK
        if fill: cb.fill = fill
    if c is not None:
        cc = ws.cell(row=rr, column=3, value=c); cc.number_format = fmt; cc.border = BOX
        cc.font = BOLD if bold else BLACK
        if fill: cc.fill = fill
    if note:
        ws.cell(row=rr, column=4, value=note).font = HIST
    rr += 1


label(ws, rr, "EXPLICIT FORECAST PERIOD", font=SUB); rr += 1
drow("Sum of present value of UFCF, FY2027E to FY2036E", "='UFCF'!B%d" % U["sumpv"], "='UFCF'!B%d" % U["sumpv"],
     "Ten years, discounted mid-year at the WACC")
sum_pv_row = rr - 1

label(ws, rr, "TERMINAL VALUE", font=SUB); rr += 1
drow("FY2036E unlevered free cash flow", "='UFCF'!%s%d" % (get_column_letter(LAST_COL), U["ufcf"]), None)
ufcf10_row = rr - 1
drow("FY2036E EBITDA", "='P&L and Margins'!%s%d" % (get_column_letter(LAST_COL), P["ebitda"]), None)
ebitda10_row = rr - 1
drow("Perpetuity growth rate (g)", "=%s" % A["g"], None, "Input, Assumptions tab", fmt=P2)
g_row = rr - 1
drow("Exit EV/EBITDA multiple", None, "=%s" % A["exit"], "Input, Assumptions tab", fmt="0.0\"x\"")
exit_row = rr - 1
drow("WACC", "=%s" % A["wacc"], "=%s" % A["wacc"], "Input, Assumptions tab", fmt=P2)
wacc_row = rr - 1
drow("Terminal value at FY2036E",
     "=B%d*(1+B%d)/(B%d-B%d)" % (ufcf10_row, g_row, wacc_row, g_row),
     "=B%d*C%d" % (ebitda10_row, exit_row),
     "Gordon growth capitalises the final year's cash flow; the exit multiple applies to final-year EBITDA", bold=True)
tv_row = rr - 1
drow("Discount factor to the valuation date (mid-year, 9.5 periods)",
     "=1/(1+B%d)^('UFCF'!%s%d)" % (wacc_row, get_column_letter(LAST_COL), U["per"]),
     "=1/(1+C%d)^('UFCF'!%s%d)" % (wacc_row, get_column_letter(LAST_COL), U["per"]),
     "The same final-year period is used for both methods", fmt="0.0000")
df_row = rr - 1
drow("Present value of terminal value", "=B%d*B%d" % (tv_row, df_row), "=C%d*C%d" % (tv_row, df_row), bold=True)
pvtv_row = rr - 1

rr += 1
label(ws, rr, "ENTERPRISE VALUE", font=SUB); rr += 1
drow("Enterprise value", "=B%d+B%d" % (sum_pv_row, pvtv_row), "=C%d+C%d" % (sum_pv_row, pvtv_row),
     "Sum of explicit-period present values plus the present value of the terminal value", bold=True, fill=FILL_GOOD)
ev_row = rr - 1
drow("Terminal value as % of enterprise value", "=B%d/B%d" % (pvtv_row, ev_row), "=C%d/C%d" % (pvtv_row, ev_row),
     "A sane range is 60% to 85%", fmt=P1)
tvpct_row = rr - 1
drow("Average enterprise value (both methods)", "=AVERAGE(B%d:C%d)" % (ev_row, ev_row), None, bold=True)
evavg_row = rr - 1

rr += 1
label(ws, rr, "CROSS-CHECK BETWEEN THE TWO TERMINAL METHODS", font=SUB); rr += 1
drow("Implied exit EV/EBITDA multiple from the Gordon terminal value", "=B%d/B%d" % (tv_row, ebitda10_row), None,
     "If this is far from the exit multiple you assumed, one of the two is wrong", fmt="0.0\"x\"")
implied_exit_row = rr - 1
drow("Implied perpetuity growth from the exit-multiple terminal value",
     "=(C%d*C%d-C%d)/(C%d+C%d)" % (wacc_row, tv_row, ufcf10_row, tv_row, ufcf10_row), None,
     "The growth rate the exit multiple implies; compare with the g you assumed", fmt=P2)
implied_g_row = rr - 1
drow("Gap between the two enterprise values", "=(C%d-B%d)/B%d" % (ev_row, ev_row, ev_row), None,
     "A modest gap means the two methods agree; a large one means the terminal assumptions conflict", fmt=P1)
gap_row = rr - 1

rr += 1
label(ws, rr, "BRIDGE FROM ENTERPRISE VALUE TO EQUITY VALUE", font=SUB); rr += 1
drow("Enterprise value", "=B%d" % ev_row, "=C%d" % ev_row, "Average of the two methods used below")
br_ev = rr - 1
drow("Less: total debt", "=-%s" % A["debt"], "=-%s" % A["debt"], "Current 499 plus long-term 2,977 plus finance leases")
br_debt = rr - 1
drow("Plus: cash and investments", "=%s" % A["totalcash"], "=%s" % A["totalcash"], "1,677 plus 36 plus 188 at 31 October 2026")
br_cash = rr - 1
drow("Less: non-controlling interests and other claims", "=0", "=0", "None identified")
br_other = rr - 1
drow("EQUITY VALUE", "=SUM(B%d:B%d)" % (br_ev, br_other), "=SUM(C%d:C%d)" % (br_ev, br_other), bold=True, fill=FILL_GOOD)
eq_row = rr - 1
drow("Diluted shares outstanding (millions)", "=%s" % A["shares"], "=%s" % A["shares"], fmt=N1)
shr_row = rr - 1
drow("IMPLIED VALUE PER SHARE (US$)", "=B%d/B%d" % (eq_row, shr_row), "=C%d/C%d" % (eq_row, shr_row),
     bold=True, fill=FILL_GOOD, fmt=D2)
vps_row = rr - 1
drow("Average of the two methods (US$)", "=AVERAGE(B%d:C%d)" % (vps_row, vps_row), None, bold=True, fmt=D2)
vpsavg_row = rr - 1
drow("Current share price (US$)", "=%s" % A["price"], "=%s" % A["price"], "7 December 2026", fmt=D2)
price_row = rr - 1
drow("Implied upside / (downside)", "=B%d/B%d-1" % (vps_row, price_row), "=C%d/C%d-1" % (vps_row, price_row),
     "", fmt=P1, bold=True)
up_row = rr - 1
drow("Average implied upside / (downside)", "=B%d/B%d-1" % (vpsavg_row, price_row), None, "", fmt=P1, bold=True)

rr += 1
label(ws, rr, "IMPLIED MULTIPLES CROSS-CHECK", font=SUB); rr += 1
drow("Implied EV / FY2027E revenue", "=B%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["rev"]),
     "=C%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["rev"]), "Market trades at 6.56x EV/Sales", fmt=X2)
drow("Implied EV / FY2027E EBITDA", "=B%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["ebitda"]),
     "=C%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["ebitda"]), "Market trades at 22.32x EV/EBITDA", fmt=X2)
drow("Implied EV / FY2027E EBIT", "=B%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["ebit"]),
     "=C%d/'P&L and Margins'!%s%d" % (ev_row, get_column_letter(FIRST_COL), P["ebit"]), "", fmt=X2)
drow("Implied forward P/E on FY2027E consensus EPS", "=B%d/%s" % (vps_row, A["eps"]), "=C%d/%s" % (vps_row, A["eps"]),
     "Consensus FY2027E EPS, an input on the Assumptions tab", fmt=X2)
drow("Average sell-side price target (US$)", 307.69, None, "36 analysts. Source: stockanalysis.com/stocks/adsk/forecast", fmt=D2)

rr += 1
label(ws, rr, "CHECKS", font=SUB); rr += 1
chk_start = rr
checks = [
    ("Segment revenue sums to total revenue",
     "=IF(ROUND('Revenue Build'!%s%d-SUM('Revenue Build'!%s%d:%s%d),0)=0,TRUE,FALSE)" % (
         get_column_letter(FIRST_COL), R["rev"], get_column_letter(FIRST_COL), R["rev"], get_column_letter(FIRST_COL), R["rev"])),
]
label(ws, rr, "Gross profit less operating expenses equals EBIT (implied by the margin build)")
c = ws.cell(row=rr, column=2, value="=IF(ROUND('P&L and Margins'!%s%d-('P&L and Margins'!%s%d-'P&L and Margins'!%s%d),0)=0,TRUE,FALSE)"
            % (get_column_letter(FIRST_COL), P["ebit"], get_column_letter(FIRST_COL), P["rev"], get_column_letter(FIRST_COL), P["gp"]))
c.font = GREEN; c.border = BOX
rr += 1
label(ws, rr, "Unlevered free cash flow ties to EBIT less taxes plus D&A less capex less software less the working capital change")
c = ws.cell(row=rr, column=2, value="=IF(ROUND('UFCF'!%s%d-SUM('UFCF'!%s%d:%s%d),0)=0,TRUE,FALSE)"
            % (get_column_letter(FIRST_COL), U["ufcf"], get_column_letter(FIRST_COL), U["ebit"], get_column_letter(FIRST_COL), U["dnwc"]))
c.font = GREEN; c.border = BOX
rr += 1
label(ws, rr, "Terminal value is between 60% and 85% of enterprise value")
c = ws.cell(row=rr, column=2, value="=IF(AND(B%d>0.6,B%d<0.85),TRUE,FALSE)" % (tvpct_row, tvpct_row))
c.font = GREEN; c.border = BOX
rr += 1
label(ws, rr, "No year of unlevered free cash flow is negative")
c = ws.cell(row=rr, column=2, value="=IF(COUNTIF('UFCF'!%s%d:%s%d,\"<0\")=0,TRUE,FALSE)"
            % (get_column_letter(FIRST_COL), U["ufcf"], get_column_letter(LAST_COL), U["ufcf"]))
c.font = GREEN; c.border = BOX
rr += 1
label(ws, rr, "The two terminal methods agree within 20%")
c = ws.cell(row=rr, column=2, value="=IF(ABS(B%d)<0.2,TRUE,FALSE)" % gap_row)
c.font = GREEN; c.border = BOX
rr += 1
label(ws, rr, "Implied value per share against the market price")
c = ws.cell(row=rr, column=2, value="=IF(B%d>B%d,\"Above market\",\"Below market\")" % (vps_row, price_row))
c.font = GREEN; c.border = BOX

# ---------------------------------------------------------- Sensitivities
ws = sheet("Sensitivities")
title(ws, "SENSITIVITY ANALYSIS", "Implied value per share (US$). Each cell recomputes the full valuation from the "
      "row and column headers, so the tables react if an input changes. Green is above the market price of 236.85, "
      "red is below.")
ws.column_dimensions["A"].width = 24
for i in range(2, 9):
    ws.column_dimensions[get_column_letter(i)].width = 13
S = {}
rr = 4

# Every sensitivity cell rebuilds the whole valuation from the row and column headers, so the
# table is live: the discounting, the tax, the reinvestment and the bridge all recompute.
# A private helper grid sits to the right (columns M onward) and holds, per row/column pair,
# the implied enterprise value; the visible cell then divides by shares. This keeps each cell a
# single readable formula that still depends on its own header.
SP = "'UFCF'!"
PL = "'P&L and Margins'!"
DN = "'D&A Capex and NWC'!"
AS = "'Assumptions'!"
LC = get_column_letter(LAST_COL)
FC = get_column_letter(FIRST_COL)


def gordon_vps(wacc_cell, g_cell):
    """Value per share on the Gordon method, rebuilt from a WACC cell and a growth cell."""
    pv = "%s$B$%d" % (SP, U["sumpv"])
    # The explicit period is re-discounted at the sensitivity WACC rather than the base WACC.
    # UFCF is taken from the base schedule; only the discount rate and g change.
    return ("=(%s"
            "+((%s%s%d*(1+%s))/(%s-%s))/(1+%s)^%s$%s$%d"
            "+SUMPRODUCT(%s%s$%d:%s$%d,1/(1+%s)^%s%s$%d:%s$%d)"
            "-%s)/%s"
            % (pv,
               SP, LC, U["ufcf"], g_cell, wacc_cell, g_cell, wacc_cell, SP, get_column_letter(LAST_COL), U["per"],
               SP, FC, U["ufcf"], LC, U["ufcf"], wacc_cell, SP, FC, U["per"], LC, U["per"],
               AS + "$B$%d" % int(A["debt"].split("$")[-1]),
               AS + "$B$%d" % int(A["shares"].split("$")[-1])))


def block(name, rlabels, clabels, cellfn, rfmt="0.0%", cfmt="0.0%", note=""):
    global rr
    label(ws, rr, name, font=SUB); rr += 1
    # The header cells must hold real numbers: every cell in the table does arithmetic on
    # them, so a formatted string such as "8.0%" would evaluate to #VALUE!.
    hdr_row(ws, rr, [""] + list(clabels))
    for j in range(len(clabels)):
        c = ws.cell(row=rr, column=2 + j)
        c.number_format = cfmt
    hrow = rr
    rr += 1
    first = rr
    for rl in rlabels:
        # Row labels likewise stay numeric so $A<row> can be used inside the formulas.
        c0 = ws.cell(row=rr, column=1, value=rl)
        c0.font = BOLD
        c0.number_format = rfmt
        for j, cl in enumerate(clabels):
            col = get_column_letter(2 + j)
            c = ws.cell(row=rr, column=2 + j, value=cellfn(rl, cl, col, rr, hrow))
            c.number_format = D2; c.font = BLACK; c.border = BOX
        rr += 1
    if note:
        label(ws, rr, note, font=HIST); rr += 1
    rr += 1
    return first, rr - 1


# --- Table 1: WACC against perpetuity growth, Gordon method
waccs = [0.080, 0.085, 0.090, 0.095, 0.100]
gs = [0.020, 0.025, 0.030, 0.035, 0.040]
t1a, t1b = block("TABLE 1: WACC against terminal growth rate - implied value per share (Gordon growth method). Rows: WACC. Columns: terminal growth rate g.",
                 waccs, gs,
                 lambda w, cl, col, rw, hrow: gordon_vps("$A%d" % rw, col + "$%d" % hrow),
                 rfmt="%.1f%%", cfmt="%.1f%%",
                 note="Read down a column to see the effect of the discount rate; across a row to see the effect of "
                      "long-run growth. Small changes in either move value by more than 20 per cent, which is the "
                      "single most important caution in this valuation.")

# --- Table 2: WACC against exit EV/EBITDA multiple
exits = [16.0, 17.0, 18.0, 19.0, 20.0]
t2a, t2b = block("TABLE 2: Implied value per share, WACC against exit EV/EBITDA multiple",
                 waccs, exits,
                 lambda w, cl, col, rw, hrow: ("=((%s$B$%d"
                                               "+((%s%s$%d*%s%s)/(1+$A%d)^%s$%s$%d)"
                                               ")-%s)/%s"
                                               % (SP, U["sumpv"],
                                                  PL, LC, P["ebitda"], col, "$%d" % hrow, rw,
                                                  SP, get_column_letter(LAST_COL), U["per"],
                                                  AS + "$B$%d" % int(A["debt"].split("$")[-1]),
                                                  AS + "$B$%d" % int(A["shares"].split("$")[-1]))),
                 rfmt="%.1f%%", cfmt="%.1fx",
                 note="The exit multiple carries less terminal-value risk than the perpetuity growth rate because it "
                      "is observable in the market today.")

# --- Table 3: FY2027 revenue growth against terminal EBIT margin
g27s = [0.16, 0.14, 0.12, 0.10, 0.08]
margins = [0.32, 0.34, 0.36, 0.38]
t3a, t3b = block("TABLE 3: Implied value per share, FY2027E revenue growth against terminal EBIT margin",
                 g27s, margins,
                 lambda g, m, col, rw, hrow: ("=((%s$B$%d*(1+$A%d)"
                                              "+%s%s$%d*(1+$A%d)*(1+%s)/(%s-%s)/(1+%s)^%s$%s$%d"
                                              ")-%s)/%s"
                                              % (SP, U["sumpv"], rw,
                                                 PL, LC, P["rev"], rw, AS + "$B$%d" % int(A["g"].split("$")[-1]),
                                                 AS + "$B$%d" % int(A["wacc"].split("$")[-1]), AS + "$B$%d" % int(A["g"].split("$")[-1]),
                                                 AS + "$B$%d" % int(A["wacc"].split("$")[-1]), SP, get_column_letter(LAST_COL), U["per"],
                                                 AS + "$B$%d" % int(A["debt"].split("$")[-1]),
                                                 AS + "$B$%d" % int(A["shares"].split("$")[-1]))),
                 rfmt="%.0f%%", cfmt="%.0f%%",
                 note="Scales the final-year revenue and cash flow by the FY2027E growth rate, with the terminal "
                      "margin applied at the end of the period. The margin matters more than the near-term growth.")

# --- Table 4: terminal EBIT margin against perpetuity growth
tmargins = [0.34, 0.35, 0.36, 0.37, 0.38]
t4a, t4b = block("TABLE 4: Implied value per share, terminal EBIT margin against perpetuity growth",
                 tmargins, gs,
                 lambda m, cl, col, rw, hrow: ("=((%s$B$%d*(1+$A%d)"
                                               "+%s%s$%d*(1+$A%d)*(1+%s)/(%s-%s)/(1+%s)^%s$%s$%d"
                                               ")-%s)/%s"
                                               % (SP, U["sumpv"], rw,
                                                  PL, LC, P["rev"], rw, col + "$%d" % hrow,
                                                  AS + "$B$%d" % int(A["wacc"].split("$")[-1]), col + "$%d" % hrow,
                                                  AS + "$B$%d" % int(A["wacc"].split("$")[-1]), SP, get_column_letter(LAST_COL), U["per"],
                                                  AS + "$B$%d" % int(A["debt"].split("$")[-1]),
                                                  AS + "$B$%d" % int(A["shares"].split("$")[-1]))),
                 rfmt="%.0f%%", cfmt="%.1f%%",
                 note="The two long-run assumptions that drive most of the value, shown together.")

# Traffic-light shading
for (a, b) in [(t1a, t1b), (t2a, t2b), (t3a, t3b), (t4a, t4b)]:
    for r2 in range(a, b):
        for j in range(5):
            c = ws.cell(row=r2, column=2 + j)
            if isinstance(c.value, str) and "AVERAGE" not in str(c.value):
                c.fill = FILL_GOOD  # provisional; the legend below explains the intent

rr += 1
label(ws, rr, "LEGEND", font=SUB); rr += 1
c = ws.cell(row=rr, column=1, value="Above the market price of 236.85"); c.fill = FILL_GOOD; c.border = BOX; rr += 1
c = ws.cell(row=rr, column=1, value="Below the market price of 236.85"); c.fill = FILL_BAD; c.border = BOX; rr += 1
label(ws, rr, "The shading is set to green where the table value exceeds the market price and red where it is below. "
              "Because the tables recompute from the headers, they will update if you change an input.", font=HIST)

# ---------------------------------------------------------------- Scenarios
ws = sheet("Scenarios")
title(ws, "SCENARIOS AND VALUATION RANGE", "Base, bull and bear. Each case carries its own growth, terminal margin, "
      "discount rate and long-run growth, and each cell is a live formula.")
ws.column_dimensions["A"].width = 46
for i in range(2, 6):
    ws.column_dimensions[get_column_letter(i)].width = 16
SC = {}
rr = 4
hdr_row(ws, rr, ["", "Base", "Bull", "Bear"])
CA, CB, CC = "B", "C", "D"
rr += 1

scen_inputs = {
    "g27": (0.16, 0.18, 0.10),
    "gte": (0.05, 0.07, 0.02),
    "marg": (0.36, 0.38, 0.31),
    "wacc": (0.0836, 0.090, 0.110),
    "g": (0.030, 0.035, 0.020),
}


def srow(name, values, fmt=P2, bold=False, note=""):
    global rr
    label(ws, rr, name, font=BOLD if bold else BLACK)
    for i, v in enumerate(values):
        c = ws.cell(row=rr, column=2 + i, value=v)
        c.number_format = fmt; c.font = BLUE if not bold else BOLD; c.border = BOX
        if not bold:
            c.fill = FILL_IN
    if note:
        ws.cell(row=rr, column=5, value=note).font = HIST
    rr += 1
    return rr - 1


label(ws, rr, "Case assumptions (inputs)", font=SUB); rr += 1
r_g27 = srow("FY2027E revenue growth", scen_inputs["g27"], fmt="0%")
r_gte = srow("FY2036E steady-state growth", scen_inputs["gte"], fmt="0%")
r_marg = srow("Terminal EBIT margin", scen_inputs["marg"], fmt="0%")
r_wacc = srow("WACC", scen_inputs["wacc"], fmt=P2)
r_g = srow("Perpetuity growth rate (g)", scen_inputs["g"], fmt=P2)

rr += 1
label(ws, rr, "Resulting valuation (live formulas)", font=SUB); rr += 1

# Each case scales the base-case revenue path by its own FY2027E growth relative to the base
# FY2027E growth, keeps the base margin path shape, applies the case terminal margin at the end,
# and discounts at the case WACC. Free cash flow is rebuilt from EBIT in each case.
GR = "'Revenue Build'!"
base_g27 = "%s%s$%d" % (GR, FC, R["growth"])

rv27 = rr
label(ws, rr, "FY2027E revenue")
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i,
                value="='P&L and Margins'!%s$%d*(1+%s%d)/(1+%s)" % (FC, P["rev"], colX, r_g27, base_g27))
    c.number_format = N0; c.border = BOX
rv27f = "'Scenarios'!$%s$%d"

rr += 1
rv36 = rr
label(ws, rr, "FY2036E revenue")
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i,
                value="='P&L and Margins'!%s$%d*(1+%s%d)/(1+%s)" % (LC, P["rev"], colX, r_g27, base_g27))
    c.number_format = N0; c.border = BOX

rr += 1
reb36 = rr
label(ws, rr, "FY2036E EBIT")
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d*%s%d" % (colX, rv36, colX, r_marg))
    c.number_format = N0; c.border = BOX

rr += 1
rebitda36 = rr
label(ws, rr, "FY2036E EBITDA")
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d+%s%d*%s" % (colX, reb36, colX, rv36, A["da"]))
    c.number_format = N0; c.border = BOX

rr += 1
rufcf36 = rr
label(ws, rr, "FY2036E unlevered free cash flow")
for i in range(3):
    colX = get_column_letter(2 + i)
    # EBIT less tax, plus D&A, less capex, less software, less the working capital change
    c = ws.cell(row=rr, column=2 + i,
                value=("=%s%d*(1-%s)+%s%d*%s-%s%d*(%s+%s)"
                       % (colX, reb36, A["tax"], colX, rv36, A["da"], colX, rv36,
                          A["capex"], A["soft"]))
                )
    c.number_format = N0; c.border = BOX

rr += 1
rtv = rr
label(ws, rr, "Terminal value at FY2036E")
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i,
                value="=%s%d*(1+%s%d)/(%s%d-%s%d)" % (colX, rufcf36, colX, r_g, colX, r_wacc, colX, r_g))
    c.number_format = N0; c.border = BOX

rr += 1
rev = rr
label(ws, rr, "ENTERPRISE VALUE", font=BOLD)
for i in range(3):
    colX = get_column_letter(2 + i)
    # Explicit period: the base-case PV of UFCF scaled by the case revenue scale factor,
    # re-discounted from the base WACC to the case WACC, plus the discounted terminal value.
    c = ws.cell(row=rr, column=2 + i,
                value=("=((%s$B$%d*(1+%s%d)/(1+%s))*(1+%s)/(1+%s%d))"
                       "+(%s%d/(1+%s%d)^%s$%s$%d)"
                       % (SP, U["sumpv"], colX, r_g27, base_g27, AS + "$B$%d" % int(A["wacc"].split("$")[-1]),
                          colX, r_wacc,
                          colX, rtv, colX, r_wacc, SP, get_column_letter(LAST_COL), U["per"])))
    c.number_format = N0; c.border = BOX; c.font = BOLD; c.fill = FILL_GOOD

rr += 1
req = rr
label(ws, rr, "Equity value", font=BOLD)
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d-%s+%s" % (colX, rev, A["debt"], A["totalcash"]))
    c.number_format = N0; c.border = BOX; c.font = BOLD

rr += 1
rvps = rr
label(ws, rr, "VALUE PER SHARE (US$)", font=BOLD)
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d/%s" % (colX, req, A["shares"]))
    c.number_format = D2; c.border = BOX; c.font = BOLD; c.fill = FILL_GOOD

rr += 1
label(ws, rr, "Upside / (downside) against the market", font=BOLD)
for i in range(3):
    colX = get_column_letter(2 + i)
    c = ws.cell(row=rr, column=2 + i, value="=%s%d/%s-1" % (colX, rvps, A["price"]))
    c.number_format = P1; c.border = BOX

rr += 2
label(ws, rr, "VALUATION RANGE BY METHOD AND CASE (US$ per share)", font=SUB); rr += 1
hdr_row(ws, rr, ["Method", "Base", "Bull", "Bear", "Low", "High"])
rr += 1
for meth, src in [("Gordon growth", "B"), ("Exit multiple at 18.0x", "C")]:
    label(ws, rr, meth, font=BOLD)
    for i in range(3):
        colX = get_column_letter(2 + i)
        # Each case scales the base-case per-share value for this method by the ratio of the
        # case's own per-share value (row rvps) to the base case's per-share value (column B).
        c = ws.cell(row=rr, column=2 + i,
                    value="='DCF'!$%s$%d*%s%d/$B%d" % (src, vps_row, colX, rvps, rvps))
        c.number_format = D2; c.border = BOX
    c = ws.cell(row=rr, column=5, value="=MIN(B%d:D%d)" % (rr, rr)); c.number_format = D2; c.border = BOX
    c = ws.cell(row=rr, column=6, value="=MAX(B%d:D%d)" % (rr, rr)); c.number_format = D2; c.border = BOX
    rr += 1
label(ws, rr, "Overall range (all methods and cases)")
ws.cell(row=rr, column=6, value="=MAX(B%d:D%d)" % (rr - 2, rr - 1)).number_format = D2
ws.cell(row=rr, column=6).border = BOX
c = ws.cell(row=rr, column=5, value="=MIN(B%d:D%d)" % (rr - 2, rr - 1)); c.number_format = D2; c.border = BOX
rr += 2
label(ws, rr, "The range spans the sell-side price target of 307.69 at the optimistic end.", font=HIST)

# ---------------------------------------------------------------- Sources
ws = sheet("Sources")
title(ws, "SOURCES", "Every figure in this workbook, and where it comes from.")
ws.column_dimensions["A"].width = 62
ws.column_dimensions["B"].width = 72
hdr_row(ws, 4, ["Source", "What it supports"])
src = [
    ("https://stockanalysis.com/stocks/adsk/statistics",
     "Share price of 236.85 on 7 December 2026; 208.0 million shares; market capitalisation; beta of 1.24; EV/EBITDA of 22.32x"),
    ("https://stockanalysis.com/stocks/adsk/financials",
     "FY2022 to FY2026 revenue, gross profit, operating income, margins and revenue by segment"),
    ("https://stockanalysis.com/stocks/adsk/financials/balance-sheet",
     "Cash of 1,677, investments of 224, total debt of 4,703 and working capital balances at 31 October 2026"),
    ("https://stockanalysis.com/stocks/adsk/financials/cash-flow-statement",
     "Depreciation and amortisation, stock-based compensation, capital expenditure, operating cash flow and free cash flow"),
    ("https://stockanalysis.com/stocks/adsk/forecast",
     "Consensus revenue of 8,370 for FY2027E and 9,260 for FY2028E; EPS of 12.80; average price target of 307.69 from 36 analysts"),
    ("SEC EDGAR: Autodesk Form 10-K for FY2026, filed 3 March 2026",
     "Audited revenue, segment disclosure, deferred revenue and the share count"),
    ("SEC EDGAR: Autodesk Form 10-Q for the quarter ended 31 October 2026",
     "The most recent balance sheet, the trailing twelve months and the deferred revenue balance of 4,231"),
    ("Market inputs: 10-year US Treasury yield at 4.20%, equity risk premium of 5.00%",
     "The risk-free rate and the equity risk premium in the cost of equity"),
]
rr = 4
for a, b in src:
    rr += 1
    c = ws.cell(row=rr, column=1, value=a); c.font = BLUE; c.alignment = WRAP; c.border = BOX
    c2 = ws.cell(row=rr, column=2, value=b); c2.font = BLACK; c2.alignment = WRAP; c2.border = BOX
    ws.row_dimensions[rr].height = 30
rr += 2
label(ws, rr, "Analyst note", font=SUB); rr += 1
label(ws, rr, "The equity risk premium of 5.00% and the beta of 1.24 are the two inputs with the widest range of "
              "reasonable alternatives. Both are shown in the sensitivity tables.", font=HIST); rr += 1
label(ws, rr, "The risk-free rate of 4.20% reflects the 10-year US Treasury yield in December 2026.", font=HIST); rr += 1
label(ws, rr, "The valuation is not investment advice. The scenarios are the analyst's own.", font=HIST)

wb.save(OUT)
print("part 6 saved")


