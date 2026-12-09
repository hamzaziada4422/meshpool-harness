#!/usr/bin/env python3
"""modelkit: build formula-driven financial models in Excel from a JSON inputs file.

Commands
  dcf  INPUTS.json -o MODEL.xlsx    FCFF DCF: scenarios, CAPM WACC, mid-year and stub, Gordon and exit TV,
                                    equity bridge, two live sensitivity grids, checks sheet, sources
  lbo  INPUTS.json -o MODEL.xlsx    LBO: sources and uses, operating build, debt schedule with mandatory
                                    amortization and cash sweep, returns (IRR, MOIC), sensitivity, checks

Every number the model computes is a live Excel formula. Inputs are blue, formulas black, links to
another sheet green. After building, run the xlsx skill's recalc.py, then modelaudit.py.
"""
import argparse, json, re, sys
import kitenv
kitenv.need("openpyxl")
kitenv.use_soffice()

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.comments import Comment

# ---------------- house style ----------------
FONT = "Arial"
BLUE, BLACK, GREEN = "0000FF", "000000", "008000"
HDR_FILL = PatternFill("solid", fgColor="1F3864")
SEC_FILL = PatternFill("solid", fgColor="D9E1F2")
KEY_FILL = PatternFill("solid", fgColor="FFFF00")   # key assumptions the user should review
OUT_FILL = PatternFill("solid", fgColor="E2EFDA")
TOP = Border(top=Side(style="thin", color="000000"))
NUM = '#,##0.0;(#,##0.0);"-"'
NUM0 = '#,##0;(#,##0);"-"'
PCT = '0.0%;(0.0%);"-"'
MULT = '0.0"x"'
PS = '#,##0.00;(#,##0.00);"-"'
YR = "@"


def f(color=BLACK, bold=False, italic=False, size=10):
    return Font(name=FONT, color=color, bold=bold, italic=italic, size=size)


class Sheet:
    """Small helper: write labels, inputs (blue), formulas (black) and links (green) with formats."""

    def __init__(self, wb, name, widths=None):
        self.ws = wb.create_sheet(name)
        self.ws.sheet_view.showGridLines = False
        for col, w in (widths or {}).items():
            self.ws.column_dimensions[col].width = w

    def title(self, text, sub=None):
        self.ws["A1"] = text
        self.ws["A1"].font = f(bold=True, size=14)
        if sub:
            self.ws["A2"] = sub
            self.ws["A2"].font = f(color="595959", italic=True)

    def section(self, row, text, ncols):
        for c in range(1, ncols + 1):
            cell = self.ws.cell(row=row, column=c)
            cell.fill = HDR_FILL
            cell.font = f("FFFFFF", bold=True)
        self.ws.cell(row=row, column=1, value=text)

    def label(self, ref, text, bold=False, indent=0):
        c = self.ws[ref]
        c.value = text
        c.font = f(bold=bold)
        c.alignment = Alignment(indent=indent)

    def put(self, ref, value, fmt=None, kind="formula", bold=False, note=None, key=False):
        c = self.ws[ref]
        c.value = value
        if kind in ("formula", "link") and isinstance(value, str) and value.startswith("="):
            # house rule: a pure link to another sheet is green; any calculation is black
            pure = re.fullmatch(r"=-?(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+", value.strip())
            kind = "link" if pure else "formula"
        color = {"input": BLUE, "formula": BLACK, "link": GREEN}[kind]
        c.font = f(color, bold=bold)
        if fmt:
            c.number_format = fmt
        if note:
            c.comment = Comment(note, "model")
        if key:
            c.fill = KEY_FILL
        return c


def add_conditional_formats(wb, checks_range=None, summary_flag=None, grids=()):
    """Conditional formatting with a job to do, nothing decorative:
    - check statuses and the overall flag: green when 1, red when 0, so a failed check is seen at a glance;
    - sensitivity grids: a three-color scale, low red, middle white, high green, so the shape of the risk shows.
    Negative numbers show in parentheses through the number format, not through conditional formatting.
    Rules cover their own cells only, so they survive rows inserted elsewhere."""
    from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
    green = PatternFill("solid", start_color="C6EFCE", end_color="C6EFCE")
    red = PatternFill("solid", start_color="FFC7CE", end_color="FFC7CE")
    gfont = Font(name="Arial", size=10, color="006100", bold=True)
    rfont = Font(name="Arial", size=10, color="9C0006", bold=True)
    for sheet, rng in [x for x in (checks_range, summary_flag) if x]:
        ws = wb[sheet]
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["1"], fill=green, font=gfont))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["0"], fill=red, font=rfont))
    for sheet, rng in grids:
        wb[sheet].conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="F8696B", mid_type="percentile",
                                                                 mid_value=50, mid_color="FFFFFF", end_type="max", end_color="63BE7B"))


# =====================================================================================
# DCF
# =====================================================================================
def build_dcf(inp, out):
    sc_names = list(inp["scenarios"].keys())
    assert len(sc_names) == 3, "give exactly three scenarios (e.g. Base, Bear, Bull)"
    N = len(inp["scenarios"][sc_names[0]]["growth"])
    for s in sc_names:
        for k in ("growth", "ebitda_margin", "da_pct", "capex_pct", "nwc_pct"):
            assert len(inp["scenarios"][s][k]) == N, f"{s}.{k} must have {N} values"
    cur, unit = inp.get("currency", "USD"), inp.get("unit", "mn")
    base_year = int(inp["base_year"])
    wb = Workbook()
    wb.remove(wb.active)

    # ---------------- Inputs ----------------
    I = Sheet(wb, "Inputs", {"A": 46, "B": 14, "C": 4})
    for j in range(N):
        I.ws.column_dimensions[L(4 + j)].width = 11
    I.title(f"{inp['company']}: inputs", f"Blue = input. Yellow = key judgment input. Units: {cur} {unit} unless stated.")
    r = 4
    I.section(r, "General", 3 + N)
    rows = {}

    def inrow(key, text, val, fmt, note=None, keyfill=False):
        nonlocal r
        r += 1
        I.label(f"A{r}", text)
        I.put(f"B{r}", val, fmt, "input", note=note, key=keyfill)
        rows[key] = r

    inrow("price", f"Current share price ({cur})", inp["price"], PS, inp.get("notes", {}).get("price"))
    inrow("shares", f"Diluted shares outstanding ({unit})", inp["shares"], NUM, inp.get("notes", {}).get("shares"))
    inrow("base_rev", f"Revenue, FY{base_year}A ({cur} {unit})", inp["base_revenue"], NUM, inp.get("notes", {}).get("base_revenue"))
    inrow("base_nwc", f"Net working capital, FY{base_year}A ({cur} {unit})", inp["base_nwc"], NUM, inp.get("notes", {}).get("base_nwc"))
    inrow("tax", "Tax rate", inp["tax_rate"], PCT, inp.get("notes", {}).get("tax_rate"))
    inrow("stub", "First-year fraction in the valuation (1 = full year)", inp.get("stub", 1.0), "0.00",
          "Share of the first projection year still ahead of the valuation date")
    inrow("mid", "Mid-year convention (1 = on, 0 = off)", 1 if inp.get("mid_year", True) else 0, "0")
    inrow("sel", "Scenario selector (1, 2 or 3)", 1, "0", "1 = " + sc_names[0] + ", 2 = " + sc_names[1] + ", 3 = " + sc_names[2], keyfill=True)
    r += 1
    for k, nm in enumerate(sc_names, 1):
        r += 1
        I.label(f"A{r}", f"  {k} = {nm}")
        I.put(f"B{r}", nm, None, "input")
        rows[f"scname{k}"] = r

    r += 2
    I.section(r, "Cost of capital (CAPM)", 3 + N)
    w = inp["wacc"]
    inrow("rf", "Risk-free rate", w["rf"], PCT, w.get("rf_note"), True)
    inrow("beta", "Levered beta", w["beta"], "0.00", w.get("beta_note"), True)
    inrow("erp", "Equity risk premium", w["erp"], PCT, w.get("erp_note"), True)
    inrow("crp", "Country risk premium", w.get("crp", 0.0), PCT, w.get("crp_note"))
    inrow("size", "Size or specific risk premium", w.get("size", 0.0), PCT)
    inrow("kd", "Pre-tax cost of debt", w["kd"], PCT, w.get("kd_note"))
    inrow("dv", "Target debt / (debt + equity)", w["debt_weight"], PCT, w.get("dv_note"))

    r += 2
    I.section(r, "Terminal value", 3 + N)
    t = inp["terminal"]
    inrow("g", "Perpetual growth rate", t["g"], PCT, t.get("g_note"), True)
    inrow("mult", "Exit EV / EBITDA multiple", t["exit_multiple"], MULT, t.get("mult_note"), True)
    inrow("method", "Method used for the headline value (1 = growth, 2 = exit multiple)", 1 if t.get("method", "growth") == "growth" else 2, "0")

    r += 2
    I.section(r, "Enterprise value to equity value", 3 + N)
    b = inp["bridge"]
    inrow("debt", "Gross debt", b["debt"], NUM, b.get("debt_note"))
    inrow("leases", "Lease liabilities", b.get("leases", 0.0), NUM)
    inrow("cash", "Cash and short-term investments", b["cash"], NUM, b.get("cash_note"))
    inrow("nci", "Non-controlling interests", b.get("nci", 0.0), NUM)
    inrow("other", "Other claims (pensions, provisions)", b.get("other", 0.0), NUM)

    # scenario blocks: one row per driver per scenario, columns D.. = projection years
    r += 2
    I.section(r, "Scenario drivers by year", 3 + N)
    r += 1
    I.label(f"A{r}", "Fiscal year", bold=True)
    for j in range(N):
        I.put(f"{L(4 + j)}{r}", f"{base_year + 1 + j}E", YR, "input")
        I.ws[f"{L(4 + j)}{r}"].font = f(bold=True)
        I.ws[f"{L(4 + j)}{r}"].alignment = Alignment(horizontal="right")
    drivers = [("growth", "Revenue growth"), ("ebitda_margin", "EBITDA margin"), ("da_pct", "D&A, % of revenue"),
               ("capex_pct", "Capex, % of revenue"), ("nwc_pct", "Net working capital, % of revenue")]
    for k, nm in enumerate(sc_names, 1):
        r += 1
        I.label(f"A{r}", nm, bold=True)
        I.ws[f"A{r}"].fill = SEC_FILL
        for key, text in drivers:
            r += 1
            I.label(f"A{r}", text, indent=1)
            for j, v in enumerate(inp["scenarios"][nm][key]):
                I.put(f"{L(4 + j)}{r}", v, PCT, "input")
            rows[f"{key}{k}"] = r
    I.ws.freeze_panes = "B4"

    def IN(key):  # absolute reference to an input value
        return f"Inputs!$B${rows[key]}"

    # ---------------- Model ----------------
    M = Sheet(wb, "Model", {"A": 44, "B": 14, "C": 12})
    first, last = 4, 4 + N - 1          # projection columns D..
    FC, LC = L(first), L(last)
    for j in range(N + 1):
        M.ws.column_dimensions[L(3 + j)].width = 12
    M.title(f"{inp['company']}: DCF model", f"{cur} {unit}. FCFF discounted at WACC. Black = formula, green = link to Inputs.")
    M.section(4, "Timeline", 3 + N)
    M.label("A5", "Fiscal year")
    M.put("C5", f"{base_year}A", YR, "input")
    for j in range(N):
        M.put(f"{L(first + j)}5", f"=Inputs!{L(first + j)}${rows['growth1'] - 1 - (rows['growth1'] - rows['growth1'])}", YR, "link")
    # header row reference: the "Fiscal year" row on Inputs sits right above the first scenario label
    hdr_row = rows["growth1"] - 2
    for j in range(N):
        M.ws[f"{L(first + j)}5"].value = f"=Inputs!{L(first + j)}{hdr_row}"
    M.label("A6", "Projection year number")
    M.put("C6", 0, "0", "input")
    for j in range(N):
        c = L(first + j)
        M.put(f"{c}6", f"={L(first + j - 1)}6+1", "0")
    M.label("A7", "Years from valuation date to period end")
    M.label("A8", "Discount period used (mid-year if on)")
    M.label("A9", "Share of year in the valuation")
    for j in range(N):
        c = L(first + j)
        M.put(f"{c}7", f"={IN('stub')}+{c}6-1", "0.00")
        M.put(f"{c}8", f"=IF({IN('mid')}=1,{c}7-IF({c}6=1,{IN('stub')}/2,0.5),{c}7)", "0.00")
        M.put(f"{c}9", f"=IF({c}6=1,{IN('stub')},1)", "0.00")

    def pick(key, c):
        col = c  # Inputs uses the same column letters for years
        return f"=CHOOSE({IN('sel')},Inputs!{col}${rows[key + '1']},Inputs!{col}${rows[key + '2']},Inputs!{col}${rows[key + '3']})"

    M.section(11, "Free cash flow to the firm", 3 + N)
    lab = {12: "Revenue growth", 13: f"Revenue", 14: "EBITDA margin", 15: "EBITDA", 16: "D&A, % of revenue",
           17: "D&A", 18: "EBIT", 19: "Taxes on EBIT", 20: "NOPAT", 21: "Capex, % of revenue", 22: "Capex",
           23: "NWC, % of revenue", 24: "Net working capital", 25: "Change in net working capital",
           26: "Free cash flow to the firm (FCFF)", 27: "FCFF counted in the valuation",
           28: "Discount factor", 29: "Present value of FCFF"}
    for rr, tx in lab.items():
        M.label(f"A{rr}", tx, bold=rr in (13, 15, 26, 29), indent=0 if rr in (13, 15, 26, 29) else 1)
    M.put("C13", f"={IN('base_rev')}", NUM, "link")
    M.put("C24", f"={IN('base_nwc')}", NUM, "link")
    for j in range(N):
        c, p = L(first + j), L(first + j - 1)
        M.put(f"{c}12", pick("growth", c), PCT, "link")
        M.put(f"{c}13", f"={p}13*(1+{c}12)", NUM, bold=True)
        M.put(f"{c}14", pick("ebitda_margin", c), PCT, "link")
        M.put(f"{c}15", f"={c}13*{c}14", NUM, bold=True)
        M.put(f"{c}16", pick("da_pct", c), PCT, "link")
        M.put(f"{c}17", f"={c}13*{c}16", NUM)
        M.put(f"{c}18", f"={c}15-{c}17", NUM)
        M.put(f"{c}19", f"=-MAX({c}18,0)*{IN('tax')}", NUM)
        M.put(f"{c}20", f"={c}18+{c}19", NUM)
        M.put(f"{c}21", pick("capex_pct", c), PCT, "link")
        M.put(f"{c}22", f"=-{c}13*{c}21", NUM)
        M.put(f"{c}23", pick("nwc_pct", c), PCT, "link")
        M.put(f"{c}24", f"={c}13*{c}23", NUM)
        M.put(f"{c}25", f"=-({c}24-{p}24)", NUM)
        M.put(f"{c}26", f"={c}20+{c}17+{c}22+{c}25", NUM, bold=True)
        M.put(f"{c}27", f"={c}26*{c}9", NUM)
        M.put(f"{c}28", f"=1/(1+$B$37)^{c}8", "0.0000")
        M.put(f"{c}29", f"={c}27*{c}28", NUM, bold=True)
    for c in [L(first + j) for j in range(N)]:
        M.ws[f"{c}26"].border = TOP

    M.section(31, "Cost of capital", 3)
    wrows = [(32, "Cost of equity (CAPM + premiums)", f"={IN('rf')}+{IN('beta')}*{IN('erp')}+{IN('crp')}+{IN('size')}", PCT),
             (33, "After-tax cost of debt", f"={IN('kd')}*(1-{IN('tax')})", PCT),
             (34, "Equity weight", f"=1-{IN('dv')}", PCT),
             (35, "Debt weight", f"={IN('dv')}", PCT),
             (36, "Weights check (must be 100%)", "=B34+B35", PCT),
             (37, "WACC", "=B34*B32+B35*B33", PCT)]
    for rr, tx, fm, fmt in wrows:
        M.label(f"A{rr}", tx, bold=rr == 37)
        M.put(f"B{rr}", fm, fmt, "formula" if "Inputs" not in fm or rr > 33 else "formula", bold=rr == 37)

    M.section(39, "Terminal value and enterprise value", 3)
    v = [(40, "Sum of PV of FCFF", f"=SUM({FC}29:{LC}29)", NUM),
         (41, "Final-year FCFF (full year)", f"={LC}26", NUM),
         (42, "Final-year EBITDA", f"={LC}15", NUM),
         (43, "Terminal value, perpetual growth", f"=B41*(1+{IN('g')})/(B37-{IN('g')})", NUM),
         (44, "Terminal value, exit multiple", f"=B42*{IN('mult')}", NUM),
         (45, "Discount factor at end of final year", f"=1/(1+B37)^{LC}7", "0.0000"),
         (46, "PV of terminal value, growth", "=B43*B45", NUM),
         (47, "PV of terminal value, exit multiple", "=B44*B45", NUM),
         (48, "Enterprise value, growth method", "=B40+B46", NUM),
         (49, "Enterprise value, exit-multiple method", "=B40+B47", NUM),
         (50, "Implied exit multiple of the growth method", "=B43/B42", MULT),
         (51, "Implied perpetual growth of the exit method", "=(B44*B37-B41)/(B44+B41)", PCT),
         (52, "Terminal value share of EV, growth method", "=B46/B48", PCT)]
    for rr, tx, fm, fmt in v:
        M.label(f"A{rr}", tx, bold=rr in (48, 49))
        M.put(f"B{rr}", fm, fmt, bold=rr in (48, 49))

    M.section(54, "Equity value per share", 3)
    e = [(55, "Net debt and other claims", f"={IN('debt')}+{IN('leases')}-{IN('cash')}+{IN('nci')}+{IN('other')}", NUM),
         (56, "Equity value, growth method", "=B48-B55", NUM),
         (57, "Equity value, exit-multiple method", "=B49-B55", NUM),
         (58, f"Value per share, growth method ({cur})", f"=B56/{IN('shares')}", PS),
         (59, f"Value per share, exit-multiple method ({cur})", f"=B57/{IN('shares')}", PS),
         (60, f"Headline value per share ({cur})", f"=IF({IN('method')}=1,B58,B59)", PS),
         (61, "Upside / (downside) to current price", f"=B60/{IN('price')}-1", PCT)]
    for rr, tx, fm, fmt in e:
        M.label(f"A{rr}", tx, bold=rr in (60, 61))
        M.put(f"B{rr}", fm, fmt, bold=rr in (60, 61))
        if rr in (60, 61):
            M.ws[f"B{rr}"].fill = OUT_FILL
    M.ws.freeze_panes = "C6"

    # ---------------- Sensitivity ----------------
    X = Sheet(wb, "Sensitivity", {"A": 30, "B": 12})
    X.title("Sensitivities: value per share", f"{cur} per share. Every cell is a live formula on the Model sheet; the center cell equals the base case.")
    steps_w = inp.get("sens", {}).get("wacc_step", 0.01)
    steps_g = inp.get("sens", {}).get("g_step", 0.005)
    steps_m = inp.get("sens", {}).get("mult_step", 1.0)
    pv_expr = lambda wref: f"SUMPRODUCT(Model!${FC}$27:${LC}$27,1/(1+{wref})^Model!${FC}$8:${LC}$8)"
    # grid 1: WACC x g
    X.label("A4", "WACC (rows) x perpetual growth (columns)", bold=True)
    X.put("A5", "Step, WACC", None); X.put("B5", steps_w, PCT, "input")
    X.put("A6", "Step, growth", None); X.put("B6", steps_g, PCT, "input")
    for i in range(5):
        X.put(f"{L(3 + i)}8", f"={IN('g')}+({i}-2)*$B$6", PCT, "link")
        X.put(f"B{9 + i}", f"=Model!$B$37+({i}-2)*$B$5", PCT, "link")
    for i in range(5):
        for j in range(5):
            wref, gref = f"$B{9 + i}", f"{L(3 + j)}$8"
            fm = (f"=({pv_expr(wref)}+Model!$B$41*(1+{gref})/({wref}-{gref})/(1+{wref})^Model!${LC}$7"
                  f"-Model!$B$55)/{IN('shares')}")
            X.put(f"{L(3 + j)}{9 + i}", fm, PS)
    X.ws["E11"].fill = OUT_FILL
    # grid 2: WACC x exit multiple
    X.label("A16", "WACC (rows) x exit multiple (columns)", bold=True)
    X.put("A17", "Step, multiple", None); X.put("B17", steps_m, MULT, "input")
    for i in range(5):
        X.put(f"{L(3 + i)}19", f"={IN('mult')}+({i}-2)*$B$17", MULT, "link")
        X.put(f"B{20 + i}", f"=Model!$B$37+({i}-2)*$B$5", PCT, "link")
    for i in range(5):
        for j in range(5):
            wref, mref = f"$B{20 + i}", f"{L(3 + j)}$19"
            fm = (f"=({pv_expr(wref)}+Model!$B$42*{mref}/(1+{wref})^Model!${LC}$7"
                  f"-Model!$B$55)/{IN('shares')}")
            X.put(f"{L(3 + j)}{20 + i}", fm, PS)
    X.ws["E22"].fill = OUT_FILL
    for c in "CDEFG":
        X.ws.column_dimensions[c].width = 11

    # ---------------- Checks ----------------
    C = Sheet(wb, "Checks", {"A": 60, "B": 14, "C": 10})
    C.title("Model checks", "Every check is a live formula. Status 1 = pass. The overall flag is linked on the Summary.")
    checks = [
        ("Scenario selector is 1, 2 or 3", f"=IF(OR({IN('sel')}=1,{IN('sel')}=2,{IN('sel')}=3),0,1)", "=IF(B{r}=0,1,0)"),
        ("WACC above perpetual growth (gap, must be positive)", f"=Model!B37-{IN('g')}", "=IF(B{r}>0,1,0)"),
        ("Capital structure weights sum to 100% (difference)", "=Model!B36-1", "=IF(ABS(B{r})<0.000001,1,0)"),
        ("Revenue rows follow prior year x (1 + growth) (sum of differences)",
         f"=SUMPRODUCT(ABS(Model!{FC}13:{LC}13-Model!{L(first - 1)}13:{L(last - 1)}13*(1+Model!{FC}12:{LC}12)))", "=IF(B{r}<0.001,1,0)"),
        ("FCFF identity: EBITDA + taxes + capex + change in NWC (sum of differences)",
         f"=SUMPRODUCT(ABS(Model!{FC}26:{LC}26-(Model!{FC}15:{LC}15+Model!{FC}19:{LC}19+Model!{FC}22:{LC}22+Model!{FC}25:{LC}25)))", "=IF(B{r}<0.001,1,0)"),
        ("Sensitivity grid 1 center equals the growth-method value (difference)", "=Sensitivity!E11-Model!B58", "=IF(ABS(B{r})<0.000001,1,0)"),
        ("Sensitivity grid 2 center equals the exit-method value (difference)", "=Sensitivity!E22-Model!B59", "=IF(ABS(B{r})<0.000001,1,0)"),
        ("Terminal value share of EV at or below the limit in column D (warning only)", "=Model!B52", "=IF(B{r}<=D{r},1,0)"),
        ("Projected revenue stays positive (minimum)", f"=MIN(Model!{FC}13:{LC}13)", "=IF(B{r}>0,1,0)"),
    ]
    C.label("A4", "Check", bold=True); C.label("B4", "Value", bold=True); C.label("C4", "Status", bold=True)
    for k, (tx, val, st) in enumerate(checks):
        r = 5 + k
        C.label(f"A{r}", tx)
        C.put(f"B{r}", val, "0.000000" if "difference" in tx else (PCT if "share" in tx or "WACC" in tx else NUM), "link")
        C.put(f"C{r}", st.format(r=r), "0")
    rlast = 5 + len(checks) - 1
    tvrow = 5 + [k for k, ch in enumerate(checks) if ch[0].startswith("Terminal value share")][0]
    C.label("D4", "Limit", bold=True)
    C.put(f"D{tvrow}", inp.get("tv_share_limit", 0.85), PCT, "input")
    C.label(f"A{rlast + 2}", "All checks pass (1 = yes)", bold=True)
    C.put(f"C{rlast + 2}", f"=MIN(C5:C{rlast})", "0", bold=True)
    C.ws[f"C{rlast + 2}"].fill = OUT_FILL
    all_ref = f"Checks!$C${rlast + 2}"

    # ---------------- Summary (first sheet) ----------------
    S = Sheet(wb, "Summary", {"A": 46, "B": 16})
    wb.move_sheet("Summary", offset=-4)
    S.title(f"{inp['company']}: DCF summary", inp.get("subtitle", f"Valuation date {inp.get('valuation_date', '')}. {cur} {unit} unless stated."))
    srows = [
        ("Scenario", f"=INDEX(Inputs!$B${rows['scname1']}:$B${rows['scname3']},{IN('sel')})", None),
        ("Headline method", f"=IF({IN('method')}=1,\"Perpetual growth\",\"Exit multiple\")", None),
        (f"Value per share, headline ({cur})", "=Model!B60", PS),
        (f"Value per share, growth method ({cur})", "=Model!B58", PS),
        (f"Value per share, exit-multiple method ({cur})", "=Model!B59", PS),
        (f"Current share price ({cur})", f"={IN('price')}", PS),
        ("Upside / (downside)", "=Model!B61", PCT),
        ("Enterprise value, growth method", "=Model!B48", NUM),
        ("Equity value, growth method", "=Model!B56", NUM),
        ("WACC", "=Model!B37", PCT),
        ("Perpetual growth", f"={IN('g')}", PCT),
        ("Exit multiple", f"={IN('mult')}", MULT),
        ("Implied exit multiple of the growth method", "=Model!B50", MULT),
        ("Implied growth of the exit-multiple method", "=Model!B51", PCT),
        ("Terminal value share of EV", "=Model!B52", PCT),
        ("All checks pass (1 = yes)", f"={all_ref}", "0"),
    ]
    for k, (tx, fm, fmt) in enumerate(srows):
        r = 4 + k
        S.label(f"A{r}", tx, bold=k in (2, 6, 15))
        S.put(f"B{r}", fm, fmt, "link", bold=k in (2, 6, 15))
        if k in (2, 6, 15):
            S.ws[f"B{r}"].fill = OUT_FILL

    # ---------------- Sources ----------------
    R = Sheet(wb, "Sources", {"A": 40, "B": 70, "C": 50})
    R.title("Sources and judgment inputs", "Every hardcoded input traces to a row here, or is flagged as a judgment.")
    R.label("A4", "Input", bold=True); R.label("B4", "Source or basis", bold=True); R.label("C4", "Link", bold=True)
    for k, s in enumerate(inp.get("sources", [])):
        R.ws[f"A{5 + k}"] = s.get("input"); R.ws[f"B{5 + k}"] = s.get("source"); R.ws[f"C{5 + k}"] = s.get("url", "")
        for col in "ABC":
            R.ws[f"{col}{5 + k}"].font = f()
            R.ws[f"{col}{5 + k}"].alignment = Alignment(wrap_text=True, vertical="top")

    for ws in wb.worksheets:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
    from openpyxl.worksheet.datavalidation import DataValidation
    for key, choices, msg in (("sel", "1,2,3", "1, 2 or 3: picks the scenario every CHOOSE formula reads"),
                              ("method", "1,2", "1 = perpetual growth, 2 = exit multiple")):
        if key in rows:  # a dropdown, so a typed 4 can't silently break every CHOOSE
            dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=False, showErrorMessage=True,
                                errorTitle="Not allowed", error=msg)
            wb["Inputs"].add_data_validation(dv); dv.add(f"B{rows[key]}")
    add_conditional_formats(wb, ("Checks", f"C5:C{rlast + 2}"), ("Summary", "B19"),
                            [("Sensitivity", "C9:G13"), ("Sensitivity", "C20:G24")])
    wb.save(out)
    print(f"DCF written: {out} ({N} projection years, scenarios {', '.join(sc_names)})")


# =====================================================================================
# LBO
# =====================================================================================
def build_lbo(inp, out):
    N = int(inp["hold_years"])
    cur, unit = inp.get("currency", "USD"), inp.get("unit", "mn")
    base_year = int(inp["base_year"])
    tr = inp["tranches"]
    assert 1 <= len(tr) <= 4, "one to four debt tranches"
    for k in ("growth", "ebitda_margin", "da_pct", "capex_pct", "nwc_pct"):
        assert len(inp["operating"][k]) == N, f"operating.{k} must have {N} values"
    wb = Workbook()
    wb.remove(wb.active)
    first, last = 4, 4 + N - 1
    FC, LC = L(first), L(last)

    # ---------------- Inputs ----------------
    I = Sheet(wb, "Inputs", {"A": 46, "B": 13, "C": 13, "D": 13, "E": 13, "F": 13, "G": 13, "H": 13, "I": 13})
    I.title(f"{inp['company']}: LBO inputs", f"Blue = input. Yellow = key judgment input. {cur} {unit} unless stated.")
    rows = {}
    r = 4
    I.section(r, "Transaction", 9)

    def inrow(key, text, val, fmt, keyfill=False, note=None):
        nonlocal r
        r += 1
        I.label(f"A{r}", text)
        I.put(f"B{r}", val, fmt, "input", key=keyfill, note=note)
        rows[key] = r

    inrow("ltm_rev", f"Revenue, FY{base_year}A", inp["base_revenue"], NUM)
    inrow("ltm_ebitda", f"EBITDA, FY{base_year}A (entry basis)", inp["base_ebitda"], NUM)
    inrow("base_nwc", f"Net working capital, FY{base_year}A", inp["base_nwc"], NUM)
    inrow("entry_mult", "Entry EV / EBITDA", inp["entry_multiple"], MULT, True)
    inrow("fees", "Transaction fees, % of entry EV", inp.get("fees_pct", 0.02), PCT)
    inrow("min_cash", "Minimum cash kept on balance sheet", inp.get("min_cash", 0.0), NUM)
    inrow("exit_mult", "Exit EV / EBITDA", inp["exit_multiple"], MULT, True)
    inrow("tax", "Tax rate", inp["tax_rate"], PCT)
    inrow("cash_rate", "Interest earned on cash", inp.get("cash_rate", 0.0), PCT)
    r += 2
    I.section(r, "Debt tranches (in order of seniority)", 9)
    r += 1
    for k, h in enumerate(["Tranche", "x EBITDA", "Interest rate", "Mandatory amort., % of original p.a.", "Cash sweep (1 = yes)"]):
        I.ws.cell(row=r, column=1 + k, value=h).font = f(bold=True)
    trow0 = r + 1
    for k, t in enumerate(tr):
        r += 1
        I.put(f"A{r}", t["name"], None, "input")
        I.put(f"B{r}", t["x_ebitda"], MULT, "input", key=True)
        I.put(f"C{r}", t["rate"], PCT, "input")
        I.put(f"D{r}", t.get("amort", 0.0), PCT, "input")
        I.put(f"E{r}", 1 if t.get("sweep", False) else 0, "0", "input")
    r += 2
    I.section(r, "Operating drivers by year", 9)
    r += 1
    I.label(f"A{r}", "Fiscal year", bold=True)
    for j in range(N):
        I.put(f"{L(first + j)}{r}", f"{base_year + 1 + j}E", YR, "input")
    hdr = r
    for key, text in [("growth", "Revenue growth"), ("ebitda_margin", "EBITDA margin"), ("da_pct", "D&A, % of revenue"),
                      ("capex_pct", "Capex, % of revenue"), ("nwc_pct", "Net working capital, % of revenue")]:
        r += 1
        I.label(f"A{r}", text, indent=1)
        for j, v in enumerate(inp["operating"][key]):
            I.put(f"{L(first + j)}{r}", v, PCT, "input")
        rows[key] = r

    def IN(key):
        return f"Inputs!$B${rows[key]}"

    # ---------------- Sources and uses ----------------
    U = Sheet(wb, "Sources & Uses", {"A": 40, "B": 14, "C": 10})
    U.title("Sources and uses at entry", f"{cur} {unit}")
    U.section(4, "Uses", 3)
    U.label("A5", "Purchase enterprise value"); U.put("B5", f"={IN('ltm_ebitda')}*{IN('entry_mult')}", NUM, "link")
    U.label("A6", "Transaction fees"); U.put("B6", f"=B5*{IN('fees')}", NUM, "link")
    U.label("A7", "Cash to balance sheet (minimum cash)"); U.put("B7", f"={IN('min_cash')}", NUM, "link")
    U.label("A8", "Total uses", bold=True); U.put("B8", "=SUM(B5:B7)", NUM, bold=True)
    U.section(10, "Sources", 3)
    for k, t in enumerate(tr):
        rr = 11 + k
        U.put(f"A{rr}", f"=Inputs!$A${trow0 + k}", None, "link")
        U.put(f"B{rr}", f"=Inputs!$B${trow0 + k}*{IN('ltm_ebitda')}", NUM, "link")
        U.put(f"C{rr}", f"=B{rr}/$B${11 + len(tr) + 1}", PCT)
    eq = 11 + len(tr)
    U.label(f"A{eq}", "Sponsor equity (plug)")
    U.put(f"B{eq}", f"=B8-SUM(B11:B{eq - 1})", NUM)
    U.put(f"C{eq}", f"=B{eq}/$B${eq + 1}", PCT)
    U.label(f"A{eq + 1}", "Total sources", bold=True)
    U.put(f"B{eq + 1}", f"=SUM(B11:B{eq})", NUM, bold=True)
    U.label(f"A{eq + 3}", "Total debt / entry EBITDA")
    U.put(f"B{eq + 3}", f"=SUM(B11:B{eq - 1})/{IN('ltm_ebitda')}", MULT)

    # ---------------- Operating model ----------------
    O = Sheet(wb, "Operating", {"A": 44, "B": 12, "C": 12})
    O.title("Operating model and free cash flow", f"{cur} {unit}")
    O.label("A4", "Fiscal year", bold=True)
    O.put("C4", f"{base_year}A", YR, "input")
    for j in range(N):
        c = L(first + j)
        O.put(f"{c}4", f"=Inputs!{c}{hdr}", YR, "link")
        O.ws.column_dimensions[c].width = 12
    lab = {5: "Revenue growth", 6: "Revenue", 7: "EBITDA margin", 8: "EBITDA", 9: "D&A", 10: "EBIT",
           11: "Interest expense (from debt schedule)", 12: "Interest income on cash", 13: "Profit before tax",
           14: "Tax", 15: "Net income", 16: "Plus: D&A", 17: "Less: capex", 18: "Net working capital",
           19: "Less: increase in NWC", 20: "Free cash flow available for debt repayment"}
    for rr, tx in lab.items():
        O.label(f"A{rr}", tx, bold=rr in (6, 8, 15, 20))
    O.put("C6", f"={IN('ltm_rev')}", NUM, "link")
    O.put("C8", f"={IN('ltm_ebitda')}", NUM, "link")
    O.put("C18", f"={IN('base_nwc')}", NUM, "link")
    for j in range(N):
        c, p = L(first + j), L(first + j - 1)
        O.put(f"{c}5", f"=Inputs!{c}${rows['growth']}", PCT, "link")
        O.put(f"{c}6", f"={p}6*(1+{c}5)", NUM, bold=True)
        O.put(f"{c}7", f"=Inputs!{c}${rows['ebitda_margin']}", PCT, "link")
        O.put(f"{c}8", f"={c}6*{c}7", NUM, bold=True)
        O.put(f"{c}9", f"=-{c}6*Inputs!{c}${rows['da_pct']}", NUM, "link")
        O.put(f"{c}10", f"={c}8+{c}9", NUM)
        O.put(f"{c}11", f"=-'Debt'!{c}$TOTALINT", NUM, "link")
        O.put(f"{c}12", f"='Debt'!{c}$CASHINT", NUM, "link")
        O.put(f"{c}13", f"={c}10+{c}11+{c}12", NUM)
        O.put(f"{c}14", f"=-MAX({c}13,0)*{IN('tax')}", NUM)
        O.put(f"{c}15", f"={c}13+{c}14", NUM, bold=True)
        O.put(f"{c}16", f"=-{c}9", NUM)
        O.put(f"{c}17", f"=-{c}6*Inputs!{c}${rows['capex_pct']}", NUM, "link")
        O.put(f"{c}18", f"={c}6*Inputs!{c}${rows['nwc_pct']}", NUM, "link")
        O.put(f"{c}19", f"=-({c}18-{p}18)", NUM)
        O.put(f"{c}20", f"={c}15+{c}16+{c}17+{c}19", NUM, bold=True)

    # ---------------- Debt schedule ----------------
    D = Sheet(wb, "Debt", {"A": 44, "B": 12, "C": 12})
    D.title("Debt schedule", "Interest on opening balances (no circular reference). Mandatory amortization first, then cash sweep by seniority.")
    D.label("A4", "Fiscal year", bold=True)
    for j in range(N):
        c = L(first + j)
        D.put(f"{c}4", f"=Operating!{c}4", YR, "link")
        D.ws.column_dimensions[c].width = 12
    r = 6
    D.label(f"A{r}", "Cash available for debt repayment", bold=True)
    D.label(f"A{r + 1}", "Opening cash", indent=1)
    D.label(f"A{r + 2}", "Plus: free cash flow (after interest)", indent=1)
    D.label(f"A{r + 3}", "Less: minimum cash", indent=1)
    D.label(f"A{r + 4}", "Cash available before repayments", indent=1)
    D.label(f"A{r + 5}", "Less: mandatory amortization, all tranches", indent=1)
    D.label(f"A{r + 6}", "Cash available for the sweep", bold=True)
    CA = {"open": r + 1, "fcf": r + 2, "min": r + 3, "avail": r + 4, "mand": r + 5, "sweep": r + 6}
    tblocks = []
    r = r + 8
    for k, t in enumerate(tr):
        D.section(r, f"Tranche {k + 1}", 3 + N)
        D.put(f"B{r}", f"=Inputs!$A${trow0 + k}", None, "link")
        D.ws[f"B{r}"].font = f("FFFFFF", bold=True)
        blk = {"open": r + 1, "mand": r + 2, "sweep": r + 3, "close": r + 4, "int": r + 5}
        for key, tx in [("open", "Opening balance"), ("mand", "Mandatory amortization"), ("sweep", "Cash sweep repayment"),
                        ("close", "Closing balance"), ("int", "Interest expense")]:
            D.label(f"A{blk[key]}", tx, indent=1, bold=key == "close")
        D.label(f"B{r + 1}", "")
        tblocks.append(blk)
        r += 7
    tot = {"int": r, "close": r + 1, "cashint": r + 2, "endcash": r + 3, "lev": r + 4}
    D.label(f"A{tot['int']}", "Total interest expense", bold=True)
    D.label(f"A{tot['close']}", "Total closing debt", bold=True)
    D.label(f"A{tot['cashint']}", "Interest income on opening cash")
    D.label(f"A{tot['endcash']}", "Closing cash", bold=True)
    D.label(f"A{tot['lev']}", "Total debt / EBITDA")

    for j in range(N):
        c, p = L(first + j), L(first + j - 1)
        D.put(f"{c}{CA['open']}", f"=IF({c}$4=Operating!$D$4,{IN('min_cash')},{p}{tot['endcash']})", NUM)
        D.put(f"{c}{CA['fcf']}", f"=Operating!{c}20", NUM, "link")
        D.put(f"{c}{CA['min']}", f"=-{IN('min_cash')}", NUM, "link")
        D.put(f"{c}{CA['avail']}", f"=SUM({c}{CA['open']}:{c}{CA['min']})", NUM)
        D.put(f"{c}{CA['mand']}", "=" + "+".join(f"{c}{b['mand']}" for b in tblocks), NUM)
        D.put(f"{c}{CA['sweep']}", f"=MAX({c}{CA['avail']}+{c}{CA['mand']},0)", NUM, bold=True)
        for k, b in enumerate(tblocks):
            orig = f"('Sources & Uses'!$B${11 + k})"
            if j == 0:
                D.put(f"{c}{b['open']}", f"='Sources & Uses'!$B${11 + k}", NUM, "link")
            else:
                D.put(f"{c}{b['open']}", f"={p}{b['close']}", NUM)
            D.put(f"{c}{b['mand']}", f"=-MIN({c}{b['open']},{orig}*Inputs!$D${trow0 + k})", NUM)
            # sweep: cash left after senior tranches' sweeps, only if this tranche sweeps
            prior = "".join(f"+{c}{tblocks[q]['sweep']}" for q in range(k))
            D.put(f"{c}{b['sweep']}", f"=-IF(Inputs!$E${trow0 + k}=1,MIN({c}{b['open']}+{c}{b['mand']},MAX({c}${CA['sweep']}{prior},0)),0)", NUM)
            D.put(f"{c}{b['close']}", f"={c}{b['open']}+{c}{b['mand']}+{c}{b['sweep']}", NUM, bold=True)
            D.put(f"{c}{b['int']}", f"={c}{b['open']}*Inputs!$C${trow0 + k}", NUM)
        D.put(f"{c}{tot['int']}", "=" + "+".join(f"{c}{b['int']}" for b in tblocks), NUM, bold=True)
        D.put(f"{c}{tot['close']}", "=" + "+".join(f"{c}{b['close']}" for b in tblocks), NUM, bold=True)
        D.put(f"{c}{tot['cashint']}", f"={c}{CA['open']}*{IN('cash_rate')}", NUM)
        D.put(f"{c}{tot['endcash']}", f"={c}{CA['open']}+{c}{CA['fcf']}+{c}{CA['mand']}" +
              "".join(f"+{c}{b['sweep']}" for b in tblocks), NUM, bold=True)
        D.put(f"{c}{tot['lev']}", f"={c}{tot['close']}/Operating!{c}8", MULT)
    # patch the placeholders used on Operating
    for row in O.ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                if "$TOTALINT" in cell.value or "$CASHINT" in cell.value:
                    cell.value = cell.value.replace("$TOTALINT", f"${tot['int']}").replace("$CASHINT", f"${tot['cashint']}")
                    pure = re.fullmatch(r"=-?(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+", cell.value)
                    cell.font = f(GREEN if pure else BLACK)

    # ---------------- Returns ----------------
    Rt = Sheet(wb, "Returns", {"A": 44, "B": 14, "C": 12})
    Rt.title("Returns to the sponsor", f"{cur} {unit}. Exit at the end of the final projection year.")
    Rt.label("A4", "Exit EBITDA"); Rt.put("B4", f"=Operating!{LC}8", NUM, "link")
    Rt.label("A5", "Exit multiple"); Rt.put("B5", f"={IN('exit_mult')}", MULT, "link")
    Rt.label("A6", "Exit enterprise value", bold=True); Rt.put("B6", "=B4*B5", NUM, bold=True)
    Rt.label("A7", "Less: closing debt"); Rt.put("B7", f"=-Debt!{LC}{tot['close']}", NUM, "link")
    Rt.label("A8", "Plus: closing cash"); Rt.put("B8", f"=Debt!{LC}{tot['endcash']}", NUM, "link")
    Rt.label("A9", "Exit equity value", bold=True); Rt.put("B9", "=SUM(B6:B8)", NUM, bold=True)
    Rt.label("A10", "Sponsor equity invested"); Rt.put("B10", f"='Sources & Uses'!B{eq}", NUM, "link")
    Rt.label("A11", "MOIC", bold=True); Rt.put("B11", "=B9/B10", MULT, bold=True)
    Rt.label("A12", "IRR", bold=True); Rt.put("B12", f"=(B9/B10)^(1/{N})-1", PCT, bold=True)
    for rr in (11, 12):
        Rt.ws[f"B{rr}"].fill = OUT_FILL
    Rt.label("A14", "Equity cash flows (for the IRR function)", bold=True)
    Rt.put("C15", f"{base_year}A", YR, "input")
    Rt.put("C16", "=-B10", NUM)
    for j in range(N):
        c = L(first + j)
        Rt.put(f"{c}15", f"=Operating!{c}4", YR, "link")
        Rt.put(f"{c}16", f"=IF({c}15=Operating!{LC}4,$B$9,0)", NUM)
        Rt.ws.column_dimensions[c].width = 12
    Rt.label("A17", "IRR, from cash flows"); Rt.put("B17", f"=IRR(C16:{LC}16)", PCT)
    Rt.label("A19", "Exit multiple (rows) x entry multiple (columns): IRR", bold=True)
    Rt.put("A20", "Step, multiples"); Rt.put("B20", inp.get("sens_step", 1.0), MULT, "input")
    for i in range(5):
        Rt.put(f"{L(3 + i)}21", f"={IN('entry_mult')}+({i}-2)*$B$20", MULT, "link")
        Rt.put(f"B{22 + i}", f"={IN('exit_mult')}+({i}-2)*$B$20", MULT, "link")
    note = ("Grid holds the operating plan and the year-N debt paydown fixed: entry equity changes with the entry "
            "multiple, exit equity with the exit multiple. Exact when debt is sized on EBITDA, as here.")
    Rt.ws["A27"] = note
    Rt.ws["A27"].font = f(color="595959", italic=True)
    debt0 = "SUM('Sources & Uses'!$B$11:$B$" + str(eq - 1) + ")"
    for i in range(5):
        for j in range(5):
            em, xm = f"{L(3 + j)}$21", f"$B{22 + i}"
            entry_eq = f"({IN('ltm_ebitda')}*{em}*(1+{IN('fees')})+{IN('min_cash')}-{debt0})"
            exit_eq = f"($B$4*{xm}+$B$7+$B$8)"
            Rt.put(f"{L(3 + j)}{22 + i}", f"=IFERROR(({exit_eq}/{entry_eq})^(1/{N})-1,\"n/a\")", PCT)
    Rt.ws["E24"].fill = OUT_FILL

    # ---------------- Checks ----------------
    C = Sheet(wb, "Checks", {"A": 62, "B": 14, "C": 10})
    C.title("Model checks", "Status 1 = pass. The overall flag is linked on the Summary.")
    checks = [
        ("Sources equal uses (difference)", f"='Sources & Uses'!B{eq + 1}-'Sources & Uses'!B8", "=IF(ABS(B{r})<0.001,1,0)"),
        ("Sponsor equity is positive", f"='Sources & Uses'!B{eq}", "=IF(B{r}>0,1,0)"),
        ("Cash never below minimum (lowest closing cash less minimum)", f"=MIN(Debt!{FC}{tot['endcash']}:{LC}{tot['endcash']})-{IN('min_cash')}", "=IF(B{r}>-0.001,1,0)"),
        ("No tranche balance below zero (lowest closing balance)",
         "=MIN(" + ",".join(f"Debt!{FC}{b['close']}:{LC}{b['close']}" for b in tblocks) + ")", "=IF(B{r}>-0.001,1,0)"),
        ("Cash roll-forward ties: closing cash = opening + FCF - repayments (sum of differences)",
         f"=SUMPRODUCT(ABS(Debt!{FC}{tot['endcash']}:{LC}{tot['endcash']}-(Debt!{FC}{CA['open']}:{LC}{CA['open']}+Debt!{FC}{CA['fcf']}:{LC}{CA['fcf']}"
         + "".join(f"+Debt!{FC}{b['mand']}:{LC}{b['mand']}+Debt!{FC}{b['sweep']}:{LC}{b['sweep']}" for b in tblocks) + ")))", "=IF(B{r}<0.001,1,0)"),
        ("IRR formula equals IRR of the cash flows (difference)", "=Returns!B12-Returns!B17", "=IF(ABS(B{r})<0.000001,1,0)"),
        ("Sensitivity center equals base IRR (difference)", "=Returns!E24-Returns!B12", "=IF(ABS(B{r})<0.000001,1,0)"),
        ("Revenue rows follow prior year x (1 + growth) (sum of differences)",
         f"=SUMPRODUCT(ABS(Operating!{FC}6:{LC}6-Operating!{L(first - 1)}6:{L(last - 1)}6*(1+Operating!{FC}5:{LC}5)))", "=IF(B{r}<0.001,1,0)"),
    ]
    C.label("A4", "Check", bold=True); C.label("B4", "Value", bold=True); C.label("C4", "Status", bold=True)
    for k, (tx, val, st) in enumerate(checks):
        r = 5 + k
        C.label(f"A{r}", tx)
        C.put(f"B{r}", val, "0.000000" if "difference" in tx else NUM, "link")
        C.put(f"C{r}", st.format(r=r), "0")
    rl = 5 + len(checks) - 1
    C.label(f"A{rl + 2}", "All checks pass (1 = yes)", bold=True)
    C.put(f"C{rl + 2}", f"=MIN(C5:C{rl})", "0", bold=True)

    # ---------------- Summary ----------------
    S = Sheet(wb, "Summary", {"A": 44, "B": 16})
    wb.move_sheet("Summary", offset=-(len(wb.sheetnames) - 1))
    S.title(f"{inp['company']}: LBO summary", f"{cur} {unit}. {N}-year hold.")
    sr = [("Entry enterprise value", "='Sources & Uses'!B5", NUM), ("Entry multiple", f"={IN('entry_mult')}", MULT),
          ("Total debt at entry / EBITDA", f"='Sources & Uses'!B{eq + 3}", MULT), ("Sponsor equity", f"='Sources & Uses'!B{eq}", NUM),
          ("Exit enterprise value", "=Returns!B6", NUM), ("Exit equity value", "=Returns!B9", NUM),
          ("MOIC", "=Returns!B11", MULT), ("IRR", "=Returns!B12", PCT),
          ("Debt / EBITDA at exit", f"=Debt!{LC}{tot['lev']}", MULT), ("All checks pass (1 = yes)", f"=Checks!C{rl + 2}", "0")]
    for k, (tx, fm, fmt) in enumerate(sr):
        S.label(f"A{4 + k}", tx, bold=k in (6, 7, 9))
        S.put(f"B{4 + k}", fm, fmt, "link", bold=k in (6, 7, 9))
    for ws in wb.worksheets:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
    add_conditional_formats(wb, ("Checks", f"C5:C{rl + 2}"), ("Summary", "B13"), [("Returns", "C22:G26")])
    wb.save(out)
    print(f"LBO written: {out} ({N}-year hold, {len(tr)} tranche(s))")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("dcf", build_dcf), ("lbo", build_lbo)):
        p = sp.add_parser(name)
        p.add_argument("inputs")
        p.add_argument("-o", required=True)
        p.set_defaults(fn=fn)
    a = ap.parse_args()
    a.fn(json.load(open(a.inputs)), a.o)


if __name__ == "__main__":
    main()
