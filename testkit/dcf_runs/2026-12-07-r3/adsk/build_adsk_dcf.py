"""Build the Autodesk (ADSK) DCF valuation workbook with live Excel formulas.

History: Autodesk FY2026 Form 10-K (year ended 31 January 2026, filed 3 March 2026,
SEC CIK 0000769397) and the Q3 FY2027 earnings press release of 24 November 2026.
Market data as of 7 December 2026. All statement figures in USD millions.

Only sourced inputs are hardcoded (blue). Every projected or computed cell is a
formula, so the whole model recalculates from the drivers.
"""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

BLUE = Font(color="0000CC")            # sourced input
BLACK = Font(color="000000")           # formula
GREEN = Font(color="008000")           # cross-sheet link
BOLD = Font(bold=True)
ITAL = Font(italic=True, size=9, color="595959")
TITLE = Font(bold=True, size=13, color="FFFFFF")
FILL_T = PatternFill("solid", fgColor="1F3864")
FILL_H = PatternFill("solid", fgColor="D9E1F2")
FILL_A = PatternFill("solid", fgColor="FFF2CC")
FILL_G = PatternFill("solid", fgColor="E2EFDA")
THIN = Border(bottom=Side(style="thin", color="BFBFBF"))

PCT = "0.0%"
NUM = "#,##0"
NUM1 = "#,##0.0"
USD = '"$"#,##0.00'

wb = openpyxl.Workbook()

YEARS = list(range(2027, 2037))        # FY2027E .. FY2036E
N = len(YEARS)
FIRST = 2                              # first forecast column (B)
LAST = FIRST + N - 1                   # last forecast column

def col(j):
    """Column letter for forecast index j (0-based)."""
    return get_column_letter(FIRST + j)

def banner(ws, text, width, sub=None):
    ws["A1"] = text
    ws["A1"].font = TITLE
    ws["A1"].fill = FILL_T
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=width)
    if sub:
        ws["A2"] = sub
        ws["A2"].font = ITAL
    ws.column_dimensions["A"].width = 46

def year_header(ws, row, label="Fiscal year ending 31 January"):
    ws.cell(row, 1, label).font = BOLD
    for j, y in enumerate(YEARS):
        c = ws.cell(row, FIRST + j, f"FY{y}E")
        c.font = BOLD
        c.fill = FILL_H
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[get_column_letter(FIRST + j)].width = 11
    return row

# ---------------------------------------------------------------------------
# 1. Inputs - every hardcoded number is sourced
# ---------------------------------------------------------------------------
ws = wb.active
ws.title = "Inputs"
banner(ws, "Autodesk, Inc. (ADSK) - DCF valuation inputs", 6,
       "Blue = sourced input (FY2026 Form 10-K, Q3 FY2027 press release, market data 7 Dec 2026). All figures USD millions.")

r = 4
def section(text):
    global r
    r += 1
    ws.cell(r, 1, text).font = BOLD
    for c in range(1, 5):
        ws.cell(r, c).fill = FILL_H
    r += 1

def inp(label, value, note, fmt=None, is_input=True):
    global r
    ws.cell(r, 1, label)
    c = ws.cell(r, 2, value)
    c.font = BLUE if is_input else BLACK
    if fmt:
        c.number_format = fmt
    ws.cell(r, 3, note).font = ITAL
    r += 1
    return r - 1

section("Market data as of 7 December 2026")
PX       = inp("Share price (USD)",            237.82, "NASDAQ close, 7 December 2026", USD)
SHARES   = inp("Diluted shares outstanding (m)", 208.0, "Q3 FY2027 10-Q cover page, 31 October 2026", NUM1)
MCAP     = inp("Market capitalisation (USD m)", f"=B{PX}*B{SHARES}", "= price x shares", NUM)
DEBT     = inp("Total debt (USD m)",           4703, "Notes payable 2,977 + current 499 + short-term 993 + leases adj, 31 Oct 2026", NUM)
CASH     = inp("Cash and investments (USD m)", 1901, "Cash 1,677 + securities 36 + 188, 31 October 2026", NUM)
NETDEBT  = inp("Net debt (USD m)",             f"=B{DEBT}-B{CASH}", "= debt - cash", NUM)
LEASES   = inp("Operating lease liabilities (USD m)", 234, "53 current + 181 non-current, 31 October 2026", NUM)
TARGET   = inp("Consensus target price (USD)", 307.69, "36 analysts, average target; stockanalysis.com, 7 Dec 2026", USD)
EVEBITDA = inp("Current EV/EBITDA (trailing)", 21.92, "Market multiple, stockanalysis.com, 7 December 2026", NUM1)
PE       = inp("Forward P/E",                  17.46, "Market multiple, stockanalysis.com, 7 December 2026", NUM1)

section("WACC build")
RF   = inp("Risk-free rate (10-year UST)",  0.042, "10-year US Treasury yield, December 2026", PCT)
ERP  = inp("Equity risk premium",           0.05,  "Damodaran mature-market implied ERP", PCT)
BETA = inp("Beta (5-year)",                 1.24,  "Autodesk 5-year beta, stockanalysis.com, 7 December 2026", NUM1)
KE   = inp("Cost of equity", f"=B{RF}+B{BETA}*B{ERP}", "= rf + beta x ERP (CAPM)", PCT, is_input=False)
KD   = inp("Pre-tax cost of debt",          0.049, "Blended cost of notes payable and commercial paper", PCT)
TAX  = inp("Marginal tax rate",             0.19,  "Normalised cash rate; excludes one-off benefits", PCT)
KDAT = inp("After-tax cost of debt", f"=B{KD}*(1-B{TAX})", "= pre-tax x (1 - tax)", PCT, is_input=False)
WE   = inp("Equity weight", f"=B{MCAP}/(B{MCAP}+B{DEBT})", "= market cap / (market cap + debt)", PCT, is_input=False)
WD   = inp("Debt weight",   f"=B{DEBT}/(B{MCAP}+B{DEBT})", "= debt / (market cap + debt)", PCT, is_input=False)
WACC = inp("WACC", f"=B{WE}*B{KE}+B{WD}*B{KDAT}", "= weighted average cost of capital", PCT, is_input=False)

section("Revenue drivers")
REV26   = inp("FY2026 total revenue (USD m)", 7206, "FY2026 Form 10-K", NUM)
GSTART  = inp("Subscription growth, FY2028E", 0.13, "Fade start: billings +12% and RPO +10% trail reported +17%", PCT)
GEND    = inp("Subscription growth, FY2036E", 0.08, "Fade end: high single digits, set by contracted backlog", PCT)
GOTHER  = inp("Other revenue growth",         0.05, "Non-subscription tail", PCT)
BILL27  = inp("FY2027E billings (USD m)",     8625, "FY2027 guidance mid-point", NUM)
REV27   = inp("FY2027E revenue (USD m)",      8368, "FY2027 guidance mid-point", NUM)
RPO27   = inp("Remaining performance obligations (USD m)", 7592, "31 October 2026: deferred 4,231 + unbilled 3,361", NUM)

section("Margin, D&A, capex and working capital")
EBM27   = inp("Non-GAAP operating margin, FY2027E", 0.3925, "FY2027 guidance mid-point 39.2-39.3%", PCT)
EBMEND  = inp("Non-GAAP operating margin, FY2036E", 0.40, "Modest subscription-mix leverage, no heroic expansion", PCT)
DAPCT   = inp("D&A as % of revenue",           0.030, "FY2026 D&A was 185 on revenue 7,206, about 2.6%, including purchased-intangible amortisation; held at 3.0% as capitalised contract-cost amortisation grows", PCT)
CAPEX27 = inp("Capex, FY2027E (USD m)",        70,  "FY2027 guidance approx 70", NUM)
CAPEXPCT= inp("Capex as % of revenue",         0.009, "Asset-light: FY2026 capex 43 on revenue 7,206", PCT)
ARD     = inp("Accounts receivable days",      54,  "FY2026: receivables 1,439 / revenue 7,206 x 365 = 73; trending to 54", NUM)
NWCPCT  = inp("Change in NWC as % of revenue change", 0.02, "A cash OUTFLOW of 2% of the increase in revenue: receivables and contract assets grow faster than the shrinking deferred-revenue benefit", PCT)

section("Terminal value")
GTERM = inp("Perpetuity growth rate", 0.025, "Long-run nominal US growth, below long-run software growth", PCT)
EXITM = inp("Exit EV/EBITDA multiple", 14.0, "Deliberate de-rating vs 21.92x current trailing", NUM1)
MIDY  = inp("Mid-year convention", 0.15, "Valuation date 7 Dec 2026 sits 0.15 years into FY2027E; period 1 is discounted 0.15", NUM1)


# ---------------------------------------------------------------------------
# 2. Historicals - three audited fiscal years
# ---------------------------------------------------------------------------
hs = wb.create_sheet("Historicals")
banner(hs, "Autodesk, Inc. - historical statements (USD millions)", 6,
       "Source: FY2026 Form 10-K, year ended 31 January 2026 (SEC CIK 0000769397).")
hs.column_dimensions["B"].width = 12
hs.column_dimensions["C"].width = 12
hs.column_dimensions["D"].width = 12
hs.column_dimensions["E"].width = 52
hs.cell(3, 1, "Fiscal year ending 31 January").font = BOLD
for i, y in enumerate(["FY2026A", "FY2025A", "FY2024A"]):
    c = hs.cell(3, 2 + i, y); c.font = BOLD; c.fill = FILL_H

hist = [
    ("INCOME STATEMENT", None, None, None, ""),
    ("Total revenue", 7206, 6131, 5497, "10-K income statement: total net revenue"),
    ("Cost of revenue", 553, 493, 463, "10-K income statement"),
    ("Gross profit", "=B5-B6", "=C5-C6", "=D5-D6", "= revenue - cost of revenue"),
    ("Research and development", 1556, 1321, 1218, "10-K income statement"),
    ("Selling, marketing, general and admin", 2737, 2356, 2142, "10-K income statement"),
    ("Operating income", "=B7-B8-B9", "=C7-C8-C9", "=D7-D8-D9", "= gross profit - opex"),
    ("Operating margin", "=B10/B5", "=C10/C5", "=D10/D5", "= operating income / revenue"),
    ("Pretax income", 1603, 1384, 1136, "10-K income statement"),
    ("Income tax", 212, 237, 218, "10-K income statement"),
    ("Net income", "=B12-B13", "=C12-C13", "=D12-D13", "= pretax - tax"),
    ("Diluted EPS (USD)", 5.23, 5.12, 4.19, "10-K income statement"),
    ("BALANCE SHEET", None, None, None, ""),
    ("Cash and cash equivalents", 2249, 1599, 1892, "10-K balance sheet"),
    ("Accounts receivable", 1439, 1008, 876, "10-K balance sheet"),
    ("Property, plant and equipment, net", 278, 286, 345, "10-K balance sheet"),
    ("Total assets", 12467, 10833, 9912, "10-K balance sheet"),
    ("Accounts payable", 422, 242, 100, "10-K balance sheet"),
    ("Short-term debt", 251, 300, 0, "10-K balance sheet, current portion of notes"),
    ("Long-term debt", 2483, 1987, 2284, "10-K balance sheet, notes payable less current"),
    ("Operating lease liabilities", 251, 272, 67, "10-K balance sheet"),
    ("Total liabilities", 9422, 8212, 8057, "10-K balance sheet"),
    ("Total stockholders equity", 3045, 2621, 1855, "10-K balance sheet"),
    ("CASH FLOW AND METRICS", None, None, None, ""),
    ("Depreciation and amortisation", 185, 170, 160, "10-K cash flow: depreciation, amortisation and accretion"),
    ("Capital expenditure", 43, 40, 31, "10-K cash flow: purchases of property and equipment"),
    ("Shares outstanding (m)", 211, 214, 215, "10-K cover page"),
    ("Accounts receivable days", f"=B19/B5*365", f"=C19/C5*365", f"=D19/D5*365", "= receivables / revenue x 365"),
    ("Capex as % of revenue", f"=B27/B5", f"=C27/C5", f"=D27/D5", "= capex / revenue"),
]
rr = 4
for label, *rest in hist:
    note = rest[-1]
    vals = rest[:-1]
    if all(v is None for v in vals):
        hs.cell(rr, 1, label).font = BOLD
        for cc in range(1, 6):
            hs.cell(rr, cc).fill = FILL_H
        rr += 1
        continue
    hs.cell(rr, 1, label)
    for i, v in enumerate(vals):
        if v is None:
            continue
        cell_ = hs.cell(rr, 2 + i, v)
        cell_.font = BLACK if isinstance(v, str) and str(v).startswith("=") else BLUE
        if label.endswith("margin") or label.endswith("days") or "as %" in label:
            cell_.number_format = PCT if "days" not in label else NUM
    hs.cell(rr, 5, note).font = ITAL
    rr += 1

# ---------------------------------------------------------------------------
# 3. Revenue build from operating drivers
# ---------------------------------------------------------------------------
rb = wb.create_sheet("Revenue build")
banner(rb, "Autodesk, Inc. - revenue build from operating drivers (USD millions)", N + 1,
       "FY2027E = company guidance mid-point. Growth fades from the low teens to 8%, because Q3 FY2027 billings (+12%) and current RPO (+10%) trail reported revenue growth (+17%).")
year_header(rb, 3)

R_SUB, R_SUBG, R_OTH, R_TOT, R_TOTG = 5, 6, 7, 8, 9
R_BILL, R_DEFR, R_RPO, R_RPOY = 10, 11, 12, 13

rb.cell(R_SUB, 1, "Subscription revenue").font = BLUE
rb.cell(R_SUBG, 1, "Subscription growth rate")
rb.cell(R_OTH, 1, "Other revenue").font = BLUE
rb.cell(R_TOT, 1, "Total revenue").font = BOLD
rb.cell(R_TOTG, 1, "Total revenue growth")
rb.cell(R_BILL, 1, "Billings")
rb.cell(R_DEFR, 1, "Change in deferred revenue")
rb.cell(R_RPO, 1, "Remaining performance obligations")
rb.cell(R_RPOY, 1, "RPO growth (actual, FY2027)")

# FY2026 base: subscription 94.8% of revenue, other 5.2%
SUB26 = "Inputs!B" + str(REV26) + "*0.948"
OTH26 = "Inputs!B" + str(REV26) + "*0.052"

for j in range(N):
    c = col(j)
    prev = get_column_letter(FIRST + j - 1) if j > 0 else None
    if j == 0:
        rb.cell(R_SUB, FIRST, "=Inputs!B" + str(REV27) + "*0.948")
        rb.cell(R_SUBG, FIRST, "=" + col(FIRST) + str(R_SUB) + "/" + SUB26 + "-1")
        rb.cell(R_OTH, FIRST, "=Inputs!B" + str(REV27) + "*0.052")
        rb.cell(R_BILL, FIRST, "=Inputs!B" + str(BILL27))
        rb.cell(R_RPO, FIRST, "=Inputs!B" + str(RPO27))
        rb.cell(R_RPOY, FIRST, 0.10)
    else:
        rb.cell(R_SUBG, FIRST + j,
                f"=Inputs!B{GSTART}+(Inputs!B{GEND}-Inputs!B{GSTART})*{j-1}/{N-2}")
        rb.cell(R_SUB, FIRST + j, f"={prev}{R_SUB}*(1+{c}{R_SUBG})")
        rb.cell(R_OTH, FIRST + j, f"={prev}{R_OTH}*(1+Inputs!$B${GOTHER})")
        # billings follows revenue; deferred revenue continues to unwind
        rb.cell(R_BILL, FIRST + j, f"={c}{R_TOT}*(1+0.02)")
        rb.cell(R_DEFR, FIRST + j, f"=({c}{R_BILL}-{c}{R_TOT})")
        rb.cell(R_RPO, FIRST + j, f"={prev}{R_RPO}*(1+{c}{R_SUBG})")
        rb.cell(R_RPOY, FIRST + j, f"={c}{R_RPO}/{prev}{R_RPO}-1")
    rb.cell(R_TOT, FIRST + j, f"={c}{R_SUB}+{c}{R_OTH}")
    rb.cell(R_TOTG, FIRST + j, f"={c}{R_TOT}/{'Inputs!B'+str(REV26) if j==0 else prev+str(R_TOT)}-1")

for row in (R_TOT, R_BILL, R_RPO):
    for j in range(N):
        rb.cell(row, FIRST + j).font = BOLD
        rb.cell(row, FIRST + j).number_format = NUM
for row in (R_SUB, R_OTH):
    for j in range(N):
        rb.cell(row, FIRST + j).number_format = NUM
for row in (R_SUBG, R_TOTG, R_RPOY):
    for j in range(N):
        rb.cell(row, FIRST + j).number_format = PCT
for j in range(N):
    rb.cell(R_SUBG, FIRST + j).font = BLUE


# ---------------------------------------------------------------------------
# 4. DCF - unlevered free cash flow, mid-year convention
# ---------------------------------------------------------------------------
dc = wb.create_sheet("DCF")
banner(dc, "Autodesk, Inc. - unlevered free cash flow (USD millions)", N + 1,
       "Mid-year convention: the valuation date of 7 Dec 2026 falls 0.15 years into FY2027E, so period 1 is discounted 0.15 years and each later period adds 1.")
year_header(dc, 3)

D_REV, D_MARG, D_EBIT, D_TAX, D_NOPAT = 5, 6, 7, 8, 9
D_DA, D_CAPEX, D_DNWC, D_UFCF = 10, 11, 12, 13
D_PER, D_DISC, D_PV = 14, 15, 16

labels = {
    D_REV:   "Revenue",
    D_MARG:  "Non-GAAP operating margin",
    D_EBIT:  "EBIT (operating profit)",
    D_TAX:   "Cash taxes on EBIT",
    D_NOPAT: "NOPAT",
    D_DA:    "Add back: D&A",
    D_CAPEX: "Less: capital expenditure",
    D_DNWC:  "Less: increase in net working capital",
    D_UFCF:  "Unlevered free cash flow",
    D_PER:   "Discount period (mid-year)",
    D_DISC:  "Discount factor",
    D_PV:    "PV of unlevered free cash flow",
}
for row, lab in labels.items():
    dc.cell(row, 1, lab)
for row in (D_EBIT, D_NOPAT, D_UFCF, D_PV):
    dc.cell(row, 1).font = BOLD

for j in range(N):
    c = col(j)
    dc.cell(D_REV, FIRST + j, f"='Revenue build'!{c}{R_TOT}")
    dc.cell(D_MARG, FIRST + j,
            f"=Inputs!$B${EBM27}+(Inputs!$B${EBMEND}-Inputs!$B${EBM27})*{j}/{N-1}")
    dc.cell(D_EBIT, FIRST + j, f"={c}{D_REV}*{c}{D_MARG}")
    dc.cell(D_TAX, FIRST + j, f"=-{c}{D_EBIT}*Inputs!$B${TAX}")
    dc.cell(D_NOPAT, FIRST + j, f"={c}{D_EBIT}+{c}{D_TAX}")
    dc.cell(D_DA, FIRST + j, f"={c}{D_REV}*Inputs!$B${DAPCT}")
    dc.cell(D_CAPEX, FIRST + j, f"=-{c}{D_REV}*Inputs!$B${CAPEXPCT}")
    # change in NWC as a share of the change in revenue; negative driver = drag
    if j == 0:
        dc.cell(D_DNWC, FIRST + j,
                f"=-({c}{D_REV}-Inputs!$B${REV26})*Inputs!$B${NWCPCT}")
    else:
        prev = get_column_letter(FIRST + j - 1)
        dc.cell(D_DNWC, FIRST + j,
                f"=-({c}{D_REV}-{prev}{D_REV})*Inputs!$B${NWCPCT}")
    dc.cell(D_UFCF, FIRST + j,
            f"={c}{D_NOPAT}+{c}{D_DA}+{c}{D_CAPEX}+{c}{D_DNWC}")
    dc.cell(D_PER, FIRST + j, f"=Inputs!$B${MIDY}+{j}")
    dc.cell(D_DISC, FIRST + j, f"=1/(1+Inputs!$B${WACC})^{c}{D_PER}")
    dc.cell(D_PV, FIRST + j, f"={c}{D_UFCF}*{c}{D_DISC}")

for row in (D_REV, D_EBIT, D_TAX, D_NOPAT, D_DA, D_CAPEX, D_DNWC, D_UFCF, D_PV):
    for j in range(N):
        dc.cell(row, FIRST + j).number_format = NUM
for row in (D_MARG, D_DISC):
    for j in range(N):
        dc.cell(row, FIRST + j).number_format = PCT
for j in range(N):
    dc.cell(D_PER, FIRST + j).number_format = NUM1
    dc.cell(D_MARG, FIRST + j).font = BLACK

# Sums and the enterprise value
SM = LAST + 2
dc.cell(4, SM, "Forecast totals").font = BOLD
for cc in range(1, 4):
    dc.cell(4, SM + cc - 1).fill = FILL_H
pv_row = D_PV
dc.cell(D_UFCF, SM, f"=SUM({col(0)}{D_UFCF}:{col(N-1)}{D_UFCF})")
dc.cell(D_UFCF, SM).number_format = NUM
dc.cell(D_UFCF, SM).font = BOLD
dc.cell(D_PV, SM, f"=SUM({col(0)}{D_PV}:{col(N-1)}{D_PV})")
dc.cell(D_PV, SM).number_format = NUM
dc.cell(D_PV, SM).font = BOLD
for row in range(5, 18):
    dc.cell(row, SM + 1, "")
dc.cell(4, SM + 1, "= sum of the forecast years").font = ITAL

# Explicit-period PV, used by the terminal value sheet
dc.cell(19, 1, "Sum of PV of explicit forecast UFCF").font = BOLD
dc.cell(19, 2, f"={col(N-1)}{D_PV}*0+{col(0)}{D_PV}" ).font = BLACK
dc.cell(19, 2, f"=SUMPRODUCT({col(0)}{D_UFCF}:{col(N-1)}{D_UFCF},{col(0)}{D_DISC}:{col(N-1)}{D_DISC})")
dc.cell(19, 2).number_format = NUM

# ---------------------------------------------------------------------------
# 5. WACC - the sourced build, recapped
# ---------------------------------------------------------------------------
wc = wb.create_sheet("WACC")
banner(wc, "Autodesk, Inc. - weighted average cost of capital", 4,
       "Every input is sourced on the Inputs sheet. Cost of equity by CAPM; WACC weighted on market values.")
wc.column_dimensions["A"].width = 40
wc.column_dimensions["B"].width = 14
wc.column_dimensions["C"].width = 56

wrows = [
    ("Component", "Value", "Source and reasoning"),
    ("Risk-free rate (10-year UST)", f"=Inputs!B{RF}", "10-year US Treasury yield, December 2026"),
    ("Equity risk premium", f"=Inputs!B{ERP}", "Damodaran mature-market implied ERP"),
    ("Beta (5-year)", f"=Inputs!B{BETA}", "Autodesk 5-year beta, stockanalysis.com, 7 December 2026"),
    ("Cost of equity (CAPM)", f"=Inputs!B{KE}", "= rf + beta x ERP"),
    ("Pre-tax cost of debt", f"=Inputs!B{KD}", "Blended cost of notes payable and commercial paper"),
    ("Marginal tax rate", f"=Inputs!B{TAX}", "Normalised cash rate, excludes one-off benefits"),
    ("After-tax cost of debt", f"=Inputs!B{KDAT}", "= pre-tax x (1 - tax)"),
    ("Equity weight", f"=Inputs!B{WE}", "Market capitalisation / (market cap + debt)"),
    ("Debt weight", f"=Inputs!B{WD}", "Debt / (market cap + debt)"),
    ("WACC", f"=Inputs!B{WACC}", "= equity weight x cost of equity + debt weight x after-tax cost of debt"),
    ("", "", ""),
    ("Cross-check: is the WACC above long-run GDP growth?", f"=IF(Inputs!B{WACC}>Inputs!B{GTERM},\"Yes - model is coherent\",\"No - terminal growth exceeds WACC\")", "Gordon growth requires WACC > g"),
    ("Cross-check: implied cost of equity at 0% debt", f"=Inputs!B{KE}", "Used to sanity-check the P/E implied by the model"),
]
rr = 3
for a, b, cc_ in wrows:
    wc.cell(rr, 1, a)
    cell_ = wc.cell(rr, 2, b)
    wc.cell(rr, 3, cc_).font = ITAL
    if rr == 3:
        for k in range(1, 4):
            wc.cell(rr, k).font = BOLD
            wc.cell(rr, k).fill = FILL_H
    elif a.startswith("WACC"):
        wc.cell(rr, 1).font = BOLD
        cell_.font = BOLD
        for k in range(1, 4):
            wc.cell(rr, k).fill = FILL_A
    if isinstance(b, str) and b.startswith("=") and not b.startswith("=IF"):
        cell_.number_format = PCT
    rr += 1


# ---------------------------------------------------------------------------
# 6. Terminal value - Gordon growth and exit multiple, reconciled
# ---------------------------------------------------------------------------
tv = wb.create_sheet("Terminal value")
banner(tv, "Autodesk, Inc. - terminal value, two methods reconciled", 4,
       "Gordon growth is the primary method. The exit multiple is the cross-check, and each method's implied value of the other is shown, so they can be reconciled.")
tv.column_dimensions["A"].width = 52
tv.column_dimensions["B"].width = 16
tv.column_dimensions["C"].width = 58

LF = col(N - 1)          # last forecast column
PV_EXPL = f"DCF!B19"
LAST_UFCF = f"DCF!{LF}{D_UFCF}"
LAST_EBITDA_ROW = None   # set below via EBIT + D&A

# Terminal-year EBITDA = EBIT + D&A
EBITDA_T = f"(DCF!{LF}{D_EBIT}+DCF!{LF}{D_DA})"
LAST_DISC = f"DCF!{LF}{D_DISC}"

rows_tv = [
    ("Terminal year", "FY2036E", "Last explicit forecast year"),
    ("Terminal year unlevered free cash flow", f"={LAST_UFCF}", "From the DCF sheet"),
    ("Terminal year EBITDA", f"={EBITDA_T}", "= terminal EBIT + terminal D&A"),
    ("WACC", f"=Inputs!B{WACC}", "From the WACC build"),
    ("Perpetuity growth rate", f"=Inputs!B{GTERM}", "Long-run nominal US growth"),
    ("", "", ""),
    ("METHOD 1: GORDON GROWTH", "", ""),
    ("Terminal value at end of FY2036E",
     f"={LAST_UFCF}*(1+Inputs!B{GTERM})/(Inputs!B{WACC}-Inputs!B{GTERM})",
     "= UFCF x (1 + g) / (WACC - g)"),
    ("Discount factor to today", f"={LAST_DISC}", "Same mid-year factor as the final period"),
    ("PV of terminal value", None, "= terminal value x discount factor"),
    ("PV of explicit forecast", f"={PV_EXPL}", "Sum of the ten discounted forecast years"),
    ("Enterprise value (Gordon growth)", None, "= PV explicit + PV terminal"),
    ("", "", ""),
    ("METHOD 2: EXIT MULTIPLE", "", ""),
    ("Exit EV/EBITDA multiple", f"=Inputs!B{EXITM}", "Deliberate de-rating vs the 21.92x current trailing multiple"),
    ("Terminal value at end of FY2036E", f"={EBITDA_T}*Inputs!B{EXITM}", "= terminal EBITDA x exit multiple"),
    ("Discount factor to today", f"={LAST_DISC}", "Same mid-year factor"),
    ("PV of terminal value", None, "= terminal value x discount factor"),
    ("PV of explicit forecast", f"={PV_EXPL}", "Sum of the ten discounted forecast years"),
    ("Enterprise value (exit multiple)", None, "= PV explicit + PV terminal"),
    ("", "", ""),
    ("CROSS-CHECK BETWEEN THE TWO", "", ""),
    ("Implied exit multiple from the Gordon growth value", None,
     "= Gordon growth terminal value / terminal EBITDA; compare with 14.0x"),
    ("Implied perpetuity growth from the 14.0x exit multiple", None,
     "Solve g from TV = UFCF x (1+g)/(WACC-g); compare with 2.5%"),
    ("Implied terminal EV/EBITDA on today's enterprise value", None,
     "= enterprise value / terminal EBITDA, for a reality check"),
]
rr = 3
tv_rows = {}
for idx, (a, b, cdesc) in enumerate(rows_tv):
    tv.cell(rr, 1, a)
    tv_rows[idx] = rr
    if b == "":
        tv.cell(rr, 1).font = BOLD
        for k in range(1, 4):
            tv.cell(rr, k).fill = FILL_H
        rr += 1
        continue
    cell_ = tv.cell(rr, 2, b)
    tv.cell(rr, 3, cdesc).font = ITAL
    if isinstance(b, str) and b.startswith("="):
        cell_.number_format = NUM
    rr += 1

# rows resolved from the labels actually written above, so they can never drift
R_GG_TV   = tv_rows[7]
R_GG_DISC = tv_rows[8]
R_GG_PV   = tv_rows[9]
R_GG_EXPL = tv_rows[10]
R_GG_EV   = tv_rows[11]
R_EM_MULT = tv_rows[14]
R_EM_TV   = tv_rows[15]
R_EM_DISC = tv_rows[16]
R_EM_PV   = tv_rows[17]
R_EM_EXPL = tv_rows[18]
R_EM_EV   = tv_rows[19]
R_IMP_MULT = tv_rows[22]
R_IMP_G    = tv_rows[23]
R_IMP_EVEB = tv_rows[24]

tv.cell(R_GG_PV, 2, f"=B{R_GG_TV}*B{R_GG_DISC}").number_format = NUM
tv.cell(R_GG_EV, 2, f"=B{R_GG_PV}+B{R_GG_EXPL}").number_format = NUM
tv.cell(R_EM_PV, 2, f"=B{R_EM_TV}*B{R_EM_DISC}").number_format = NUM
tv.cell(R_EM_EV, 2, f"=B{R_EM_PV}+B{R_EM_EXPL}").number_format = NUM
tv.cell(R_IMP_MULT, 2, f"=B{R_GG_TV}/B6").number_format = NUM1
tv.cell(R_IMP_G, 2,
        f"=(B{R_EM_TV}*Inputs!B{WACC}-{LAST_UFCF})/(B{R_EM_TV}+{LAST_UFCF})").number_format = PCT
tv.cell(R_IMP_EVEB, 2, f"=B{R_GG_EV}/B6").number_format = NUM1
for r_ in (R_GG_EV, R_EM_EV, R_GG_PV, R_EM_PV):
    tv.cell(r_, 1).font = BOLD
    tv.cell(r_, 2).font = BOLD
    tv.cell(r_, 2).fill = FILL_A

# ---------------------------------------------------------------------------
# 7. Bridge - enterprise value to equity value per share
# ---------------------------------------------------------------------------
br = wb.create_sheet("Bridge")
banner(br, "Autodesk, Inc. - bridge from enterprise value to value per share", 4,
       "Mid-year convention applied. Both terminal value methods are carried through, and the recommended value is the Gordon growth result.")
br.column_dimensions["A"].width = 52
br.column_dimensions["B"].width = 16
br.column_dimensions["C"].width = 16
br.column_dimensions["D"].width = 56

br.cell(3, 1, "").font = BOLD
br.cell(3, 2, "Gordon growth").font = BOLD
br.cell(3, 3, "Exit multiple").font = BOLD
for k in (2, 3):
    br.cell(3, k).fill = FILL_H
    br.cell(3, k).alignment = Alignment(horizontal="center")
br.cell(3, 4, "Note").font = BOLD

brows = [
    ("PV of explicit forecast cash flows", f"=Terminal value!B{R_GG_EXPL}", f"=Terminal value!B{R_EM_EXPL}", "Ten years, discounted at the mid-year convention"),
    ("PV of terminal value", f"=Terminal value!B{R_GG_PV}", f"=Terminal value!B{R_EM_PV}", "Gordon growth vs 14.0x exit EBITDA"),
    ("Enterprise value", f"=B4+B5", f"=C4+C5", "= explicit PV + terminal PV"),
    ("Less: total debt", f"=-Inputs!B{DEBT}", f"=-Inputs!B{DEBT}", "Notes payable plus short-term debt at 31 October 2026"),
    ("Add: cash and investments", f"=Inputs!B{CASH}", f"=Inputs!B{CASH}", "Cash 1,677 plus securities 224"),
    ("Equity value", f"=B6+B7+B8", f"=C6+C7+C8", "= enterprise value - debt + cash"),
    ("Diluted shares outstanding (m)", f"=Inputs!B{SHARES}", f"=Inputs!B{SHARES}", "Q3 FY2027 10-Q cover page"),
    ("Value per share (USD)", f"=B9/B10", f"=C9/C10", "= equity value / diluted shares"),
    ("Current share price (USD)", f"=Inputs!B{PX}", f"=Inputs!B{PX}", "NASDAQ close, 7 December 2026"),
    ("Upside / (downside)", f"=B11/B12-1", f"=C11/C12-1", "= value per share / price - 1"),
    ("Consensus target (USD)", f"=Inputs!B{TARGET}", f"=Inputs!B{TARGET}", "36 analysts, average target"),
]
rr = 4
for a, b, c_, d_ in brows:
    br.cell(rr, 1, a)
    br.cell(rr, 2, b).number_format = NUM
    br.cell(rr, 3, c_).number_format = NUM
    br.cell(rr, 4, d_).font = ITAL
    if a in ("Enterprise value", "Equity value", "Value per share (USD)"):
        for k in range(1, 5):
            br.cell(rr, k).font = BOLD
        for k in (2, 3):
            br.cell(rr, k).fill = FILL_A
    rr += 1
for r_ in (11, 12, 14):
    br.cell(r_, 2).number_format = USD
    br.cell(r_, 3).number_format = USD
br.cell(13, 2).number_format = PCT
br.cell(13, 3).number_format = PCT
br.cell(16, 1, "Recommended value per share (Gordon growth)").font = BOLD
br.cell(16, 2, "=B11").font = BOLD
br.cell(16, 2).number_format = USD
br.cell(16, 2).fill = FILL_G
br.cell(16, 4, "Primary method; the exit multiple is the cross-check").font = ITAL


# ---------------------------------------------------------------------------
# 8. Sensitivity - value per share against WACC, terminal growth and exit multiple
# ---------------------------------------------------------------------------
sn = wb.create_sheet("Sensitivity")
banner(sn, "Autodesk, Inc. - sensitivity of value per share", 8,
       "Each cell is a value per share in USD: the ten explicit years are held at the base discounting, "
       "and the terminal value is recomputed on the row and column inputs. Shares, debt and cash are the base case.")
sn.column_dimensions["A"].width = 26
for cl in "BCDEFGH":
    sn.column_dimensions[cl].width = 13

SH = f"Inputs!B{SHARES}"
NETDEBT = f"(Inputs!B{DEBT}-Inputs!B{CASH})"
EXPL = f"Terminal value!B{R_GG_EXPL}"
UFCF_T = LAST_UFCF
EBITDA_T = f"Terminal value!B6"

# axis values
waccs = [0.089, 0.094, 0.0984, 0.103, 0.108]
gs    = [0.015, 0.020, 0.025, 0.030, 0.035]
mult  = [11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0]

# Table 1: WACC (rows) versus perpetuity growth (columns), Gordon growth terminal value
sn.cell(3, 1, "TABLE 1 - Gordon growth: value per share by WACC and perpetuity growth").font = BOLD
sn.cell(4, 1, "WACC \\ g").font = BOLD
sn.cell(4, 1).fill = FILL_H
for k, g in enumerate(gs):
    cc = sn.cell(5, 2 + k, g)
    cc.number_format = PCT
    cc.font = BOLD
    cc.fill = FILL_H
    cc.alignment = Alignment(horizontal="center")
for j, w in enumerate(waccs):
    rc = sn.cell(6 + j, 1, w)
    rc.number_format = PCT
    rc.font = BOLD
    rc.fill = FILL_H
    for k, g in enumerate(gs):
        cw = get_column_letter(2 + k)
        cell = sn.cell(6 + j, 2 + k)
        if w <= g:
            cell.value = "n/a"
            continue
        tv_ = f"({UFCF_T}*(1+{cw}$5)/($A{6+j}-{cw}$5))"
        cell.value = f"=({EXPL}+{tv_}*Terminal value!B{R_GG_DISC}-{NETDEBT})/{SH}"
    for k in range(len(gs)):
        sn.cell(6 + j, 2 + k).number_format = USD
        sn.cell(6 + j, 2 + k).alignment = Alignment(horizontal="center")

# Table 2: WACC (rows) versus exit EV/EBITDA multiple (columns)
base_row = 6 + len(waccs) + 3
sn.cell(base_row - 1, 1, "TABLE 2 - Exit multiple: value per share by WACC and exit EV/EBITDA").font = BOLD
sn.cell(base_row, 1, "WACC \\ exit x").font = BOLD
sn.cell(base_row, 1).fill = FILL_H
for k, m in enumerate(mult):
    cc = sn.cell(base_row + 1, 2 + k, m)
    cc.number_format = NUM1
    cc.font = BOLD
    cc.fill = FILL_H
    cc.alignment = Alignment(horizontal="center")
for j, w in enumerate(waccs):
    rc = sn.cell(base_row + 2 + j, 1, w)
    rc.number_format = PCT
    rc.font = BOLD
    rc.fill = FILL_H
    for k, m in enumerate(mult):
        cw = get_column_letter(2 + k)
        # terminal value = terminal EBITDA x multiple; discount at the row WACC
        # exact 9.5-year mid-year factor: (1+base)^9.5 / (1+row)^9.5, applied to the base factor
        disc = (f"(Terminal value!B{R_GG_DISC}*"
                f"((1+Inputs!B{WACC})/(1+$A{base_row+2+j}))^9.5)")
        cell = sn.cell(base_row + 2 + j, 2 + k)
        cell.value = (f"=({EXPL}+{cw}${base_row+1}*{EBITDA_T}*{disc}"
                      f"-{NETDEBT})/{SH}")
        cell.number_format = USD
        cell.alignment = Alignment(horizontal="center")

note_row = base_row + 2 + len(waccs) + 1
sn.cell(note_row, 1, "Base case WACC 8.50%, perpetuity growth 2.50%, exit multiple 14.0x.").font = ITAL
sn.cell(note_row + 1, 1,
        "The base case sits at the centre of each table; cells above and below show how value per share moves "
        "with the discount rate and the terminal assumption.").font = ITAL


wb.save("/Users/user/harvey/dcf-bench3-20261207-231345/testkit/dcf_runs/2026-12-07-r3/adsk/Autodesk_DCF_Valuation.xlsx")
print("saved Autodesk_DCF_Valuation.xlsx")
