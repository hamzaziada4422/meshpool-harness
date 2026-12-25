"""The hard test for the finance checks: ten good models of invented companies, each its own kind, layout and size, and 40
faults, each planted in a copy of one of them. Run from app/ like planted_faults.py: python ../testkit/planted_faults_40.py
-v prints whole messages, the reason beside each miss, and keeps the workbooks.

Before anything is judged the script proves its own material: the headline figures of every good model are worked out again
in plain Python, no good model holds an error or a failing check, and every planted copy recalculates, moves a figure and
still passes the checks of its own workbook (so none is given away by a red cell).

The table FAULTS says for each fault what is planted, what a finding has to name to count as caught, and why it matters."""
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import namedtuple
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, ".")
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L, range_boundaries
from openpyxl.workbook.defined_name import DefinedName

PCT, X, N0, N1, N2, DAY = "0.0%", '0.00"x"', "#,##0;(#,##0);-", "#,##0.0;(#,##0.0);-", "#,##0.00", "dd mmm yyyy"


# ---- writing cells

def put(ws, at, *lines):
    """Lines of cells from `at` down. A typed number or date is an input and stands in blue."""
    col, row, *_ = range_boundaries(at)
    for i, line in enumerate(lines):
        for j, v in enumerate(line if isinstance(line, (list, tuple)) else [line]):
            if v is not None:
                c = ws.cell(row + i, col + j, v)
                if isinstance(v, (int, float, date)) and not isinstance(v, bool):
                    c.font = Font(color="0000FF")


def head(ws, at, *cells, fill="DDE6EE"):
    col, row, *_ = range_boundaries(at)
    for j, v in enumerate(cells):
        c = ws.cell(row, col + j, v)
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor=fill)


def fill(ws, rng, value):
    """One formula across a range: {c} {r} this column and row, {p} {q} the column and the row before."""
    a, b, c, d = range_boundaries(rng)
    for r in range(b, d + 1):
        for k in range(a, c + 1):
            v = value.format(c=L(k), p=L(max(k - 1, 1)), r=r, q=r - 1) if isinstance(value, str) else value
            ws.cell(r, k).value = v


def look(ws, widths, formats, totals=()):
    for k, w in widths.items():
        ws.column_dimensions[k].width = w
    for rng, f in formats.items():
        for row in ws[rng] if ":" in rng else ((ws[rng],),):
            for c in row:
                c.number_format = f
    for rng in totals:
        for row in ws[rng]:
            for c in row:
                c.font, c.border = Font(bold=True, color=c.font.color), Border(top=Side(style="thin"))


def title(ws, text, note=""):
    ws["A1"], ws["A2"] = text, note or None
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"].font = Font(italic=True, color="666666")


def name(wb, **cells):
    for k, ref in cells.items():
        wb.defined_names[k] = DefinedName(k, attr_text=ref)


def irr(flows):
    lo, hi = -0.99, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(f / (1 + mid) ** t for t, f in enumerate(flows)) > 0 else (lo, mid)
    return lo


# ---- 1. Term loan with covenants: units in a column, years across, base and downside one under the other, March year end

def loan():
    wb = Workbook()
    t = wb.active
    t.title = "Terms"
    title(t, "Harrow Ferry Lines: five-year term loan", "Years end on 31 March. FY27 is the year to 31 March 2027.")
    head(t, "A4", "Item", "Unit", "Value", "Source")
    ts = "Term sheet of 2 March 2026, "
    put(t, "A5", ["Loan amount", "£m", 60, ts + "clause 2"], ["Issue price", "% of par", 0.985, ts + "clause 4"],
        ["Arrangement fee, paid to the lender at closing", "% of loan", 0.015, ts + "clause 5"], ["Margin over base rate", "% a year", 0.045, ts + "clause 6"],
        ["Interest is charged on", None, "Opening balance", ts + "clause 7: repayments fall on 31 March"],
        ["Minimum debt service cover", "x", 1.2, ts + "clause 19: cash flow for debt service over interest plus scheduled repayment of the same year"],
        ["Tax rate", "%", 0.25, "UK main rate"], ["Depreciation", "£m a year", 6, "Audited accounts FY26, note 11"],
        ["Cash at 31 March 2026", "£m", 9, "Audited accounts FY26"], ["Cost of selling the fleet", "% of value", 0.06, "Shipbroker's letter, February 2026"],
        ["Claims ranking ahead of the loan (crew wages, port dues)", "£m", 8, "Counsel's note on maritime liens, February 2026"])
    head(t, "A18", "By year", "Unit", "FY26 actual", "FY27", "FY28", "FY29", "FY30", "FY31", "Source")
    put(t, "A19", ["Revenue", "£m", 118, *[None] * 5, "Audited accounts FY26"], ["EBITDA", "£m", 21.5, *[None] * 5, "Audited accounts FY26"],
        ["Base rate", "%", None, 0.039, 0.037, 0.035, 0.035, 0.035, "SONIA forward curve, 27 February 2026"],
        ["Scheduled repayment", "% of loan", None, 0.05, 0.10, 0.10, 0.15, 0.15, ts + "clause 9"],
        ["Balloon at maturity", "% of loan", None, 0, 0, 0, 0, 0.45, ts + "clause 9"],
        ["Maximum net leverage", "x", None, 2.6, 2.5, 2.4, 2.3, 2.2, ts + "clause 19: net debt over EBITDA of the same year"],
        ["Capex", "£m", None, 7, 7.5, 7, 6.5, 6.5, "Management plan, dry-dock schedule"],
        ["Forced-sale value of the fleet", "£m", None, 62, 60, 56, 51.5, 47, "Shipbroker's letter, February 2026"])
    head(t, "A29", "By case", "Unit", "Base", "Downside", "Source")
    put(t, "A30", ["Revenue growth a year", "%", 0.04, -0.03, "Management plan; downside from the 2009 to 2011 fall in traffic"],
        ["EBITDA margin", "%", 0.19, 0.17, "FY26 is 18.2%; downside assumes no saving on fuel or crew"])
    look(t, {"A": 52, "B": 12, "C": 16, "D": 12, "I": 60}, {"C5": N1, "C6:C8": PCT, "C10": X, "C11": PCT, "C12:C13": N1, "C14": PCT, "C15": N1, "C19:H20": N1,
         "D21:H23": PCT, "D24:H24": X, "D25:H26": N1, "C30:D31": PCT})
    c = wb.create_sheet("Cash flow")
    title(c, "Cash flow and loan balance, £m", "Years to 31 March. Interest runs on the opening balance.")
    for top, case, col in ((4, "Base case", "C"), (25, "Downside: traffic falls 3% a year", "D")):
        r = {k: top + i for i, k in enumerate(["head", "rev", "ebitda", "dep", "int", "tax", "capex", "cfads", "rep", "h2", "open", "sched", "ball", "close",
                                               "h3", "copen", "after", "cball", "refi", "cclose"])}
        head(c, f"A{top}", case, "Unit", "FY26 actual", "FY27", "FY28", "FY29", "FY30", "FY31")
        for k, label in {"rev": "Revenue", "ebitda": "EBITDA", "dep": "Depreciation", "int": "Interest", "tax": "Tax", "capex": "Capex",
                         "cfads": "Cash flow for debt service", "rep": "Scheduled repayment", "h2": "Loan", "open": "Opening balance", "sched": "Scheduled repayment",
                         "ball": "Balloon at maturity", "close": "Closing balance", "h3": "Cash", "copen": "Opening cash", "after": "Cash flow after debt service",
                         "cball": "Balloon paid", "refi": "Refinancing needed at maturity", "cclose": "Closing cash"}.items():
            c[f"A{r[k]}"] = label
            if k not in ("h2", "h3"):
                c[f"B{r[k]}"] = "£m"
        c[f"C{r['rev']}"], c[f"C{r['ebitda']}"], c[f"C{r['close']}"], c[f"C{r['cclose']}"] = "=Terms!C19", "=Terms!C20", "=Terms!C5", "=Terms!C13"
        for k, f in {"rev": f"={{p}}{r['rev']}*(1+Terms!${col}$30)", "ebitda": f"={{c}}{r['rev']}*Terms!${col}$31", "dep": "=Terms!$C$12",
                     "int": f"={{c}}{r['open']}*(Terms!{{c}}21+Terms!$C$8)", "tax": f"=MAX(0,{{c}}{r['ebitda']}-{{c}}{r['dep']}-{{c}}{r['int']})*Terms!$C$11",
                     "capex": "=Terms!{c}25", "cfads": f"={{c}}{r['ebitda']}-{{c}}{r['tax']}-{{c}}{r['capex']}", "rep": "=Terms!$C$5*Terms!{c}22",
                     "open": f"={{p}}{r['close']}", "sched": f"=-{{c}}{r['rep']}", "ball": "=-Terms!$C$5*Terms!{c}23", "close": f"=SUM({{c}}{r['open']}:{{c}}{r['ball']})",
                     "copen": f"={{p}}{r['cclose']}", "after": f"={{c}}{r['cfads']}-{{c}}{r['int']}-{{c}}{r['rep']}", "cball": f"={{c}}{r['ball']}",
                     "refi": f"=MAX(0,-SUM({{c}}{r['copen']}:{{c}}{r['cball']}))", "cclose": f"=SUM({{c}}{r['copen']}:{{c}}{r['refi']})"}.items():
            fill(c, f"D{r[k]}:H{r[k]}", f)
        look(c, {"A": 38, "B": 7}, {f"C{top + 1}:H{top + 19}": N1}, [f"A{r[k]}:H{r[k]}" for k in ("cfads", "close", "cclose")])
    v = wb.create_sheet("Covenants")
    title(v, "Covenant tests at 31 March", "Each year is tested on the debt, EBITDA and debt service of that year.")
    for top, case, o in ((4, "Base case", 0), (12, "Downside", 21)):
        head(v, f"A{top}", case, "Unit", None, "FY27", "FY28", "FY29", "FY30", "FY31")
        put(v, f"A{top + 1}", ["Net debt", "£m"], ["Net leverage", "x"], ["Highest allowed", "x"], ["Debt service cover", "x"], ["Lowest allowed", "x"], ["Result"])
        for i, f in enumerate([f"='Cash flow'!{{c}}{17 + o}+'Cash flow'!{{c}}{22 + o}-'Cash flow'!{{c}}{23 + o}", f"={{c}}{top + 1}/'Cash flow'!{{c}}{6 + o}", "=Terms!{c}24",
                               f"='Cash flow'!{{c}}{11 + o}/('Cash flow'!{{c}}{8 + o}+'Cash flow'!{{c}}{12 + o})", "=Terms!$C$10",
                               f'=IF(AND({{c}}{top + 2}<={{c}}{top + 3},{{c}}{top + 4}>={{c}}{top + 5}),"Met","Breach")']):
            fill(v, f"D{top + 1 + i}:H{top + 1 + i}", f)
        look(v, {"A": 30}, {f"D{top + 1}:H{top + 1}": N1, f"D{top + 2}:H{top + 5}": X})
    y = wb.create_sheet("Lender")
    title(y, "What the lender earns and what it can lose, £m")
    head(y, "A4", "Return in the base case", "Unit", "Closing", "FY27", "FY28", "FY29", "FY30", "FY31")
    put(y, "A5", ["Loan at par", "£m", "=-Terms!C5"], ["Discount at issue", "£m", "=Terms!C5*(1-Terms!C6)"], ["Arrangement fee", "£m", "=Terms!C5*Terms!C7"],
        ["Interest", "£m"], ["Repayment and balloon", "£m"], ["Cash to the lender", "£m", "=SUM(C5:C9)"], ["Yield to maturity after discount and fee", "%", "=IRR(C10:H10)"])
    fill(y, "D8:H8", "='Cash flow'!{c}8")
    fill(y, "D9:H9", "=-'Cash flow'!{c}15-'Cash flow'!{c}16")
    fill(y, "D10:H10", "=SUM({c}5:{c}9)")
    head(y, "A14", "Recovery if the fleet is sold in", "Unit", None, "FY27", "FY28", "FY29", "FY30", "FY31")
    put(y, "A15", ["Forced-sale value", "£m"], ["Cost of sale", "£m"], ["Claims ranking ahead", "£m"], ["Left for the lender", "£m"], ["Loan outstanding at the start of the year", "£m"],
        ["Recovered", "£m"], ["Loss given default", "%"])
    for r, f in {15: "=Terms!{c}26", 16: "=-{c}15*Terms!$C$14", 17: "=-Terms!$C$15", 18: "=MAX(0,SUM({c}15:{c}17))", 19: "='Cash flow'!{c}14", 20: "=MIN({c}18,{c}19)",
                 21: "=1-{c}20/{c}19"}.items():
        fill(y, f"D{r}:H{r}", f)
    look(y, {"A": 44}, {"C5:H10": N1, "C11": PCT, "D15:H20": N1, "D21:H21": PCT}, ["A10:H10", "A18:H18"])
    k = wb.create_sheet("Checks")
    head(k, "A1", "Check", "Difference", "Result")
    put(k, "A2", ["Repayments and balloon add to the whole loan", "=SUM(Terms!D22:H23)-1"], ["Base loan is nil at maturity", "='Cash flow'!H17"],
        ["Downside loan is nil at maturity", "='Cash flow'!H38"], ["Lender gets the principal back", "=SUM(Lender!D9:H9)-Terms!C5"])
    fill(k, "C2:C5", '=IF(ABS(B{r})<0.001,"OK","ERROR")')
    look(k, {"A": 46}, {"B2:B5": N2})
    return wb


def loan_figures():
    out = {}
    base, rep, ball, capex = [.039, .037, .035, .035, .035], [3, 6, 6, 9, 9], [0, 0, 0, 0, 27], [7, 7.5, 7, 6.5, 6.5]
    for growth, margin, top, o in ((.04, .19, 4, 0), (-.03, .17, 12, 21)):
        rev, debt, cash, flows = 118, 60, 9, [-60 * .97]
        for i, c in enumerate("DEFGH"):
            rev *= 1 + growth
            e, it = rev * margin, debt * (base[i] + .045)
            cf = e - .25 * max(0, e - 6 - it) - capex[i]
            debt -= rep[i] + ball[i]
            cash += cf - it - rep[i] - ball[i]
            refi, cash = max(0, -cash), max(cash, 0)
            flows.append(it + rep[i] + ball[i])
            out |= {f"Covenants!{c}{top + 2}": (debt + refi - cash) / e, f"Covenants!{c}{top + 4}": cf / (it + rep[i]), f"Cash flow!{c}{23 + o}": cash}
            if o == 0:
                owed = debt + rep[i] + ball[i]
                got = min(owed, [62, 60, 56, 51.5, 47][i] * .94 - 8)
                out[f"Lender!{c}21"] = 1 - got / owed
        if o == 0:
            out["Lender!C11"] = irr(flows)
    return out


# ---- 2. Buyout with a cash sweep: named cells, a scenario switch, sources and uses side by side

def lbo():
    wb = Workbook()
    a = wb.active
    a.title = "Assumptions"
    title(a, "Project Lantern: buyout of a testing-services group", "$m unless the unit says otherwise; years to 31 December")
    head(a, "A3", "Assumption", "Unit", "Value", "Source or reason", fill="FFF2CC")
    put(a, "A4", ["Scenario running (1 management, 2 base, 3 downside)", "number", 2, "Deal team; the base case goes to committee"],
        ["EBITDA of the last twelve months", "$m", 48, "Vendor due diligence report, page 14"], ["Entry multiple (enterprise value)", "x EBITDA", 9.5, "Second-round bid"],
        ["Exit multiple (enterprise value)", "x EBITDA", 9, "Half a turn under entry"], ["Term loan", "x EBITDA", 3.5, "Bank term sheet"],
        ["Senior notes", "x EBITDA", 1.75, "Bank term sheet"], ["Advisory costs", "% of price", 0.02, "Adviser quotes"], ["Financing fees", "% of debt", 0.025, "Bank term sheet"],
        ["Minimum cash in the business", "$m", 10, "Treasurer"], ["Term loan interest, on the opening balance", "%", 0.09, "Bank term sheet"],
        ["Senior notes coupon", "%", 0.11, "Bank term sheet"], ["Mandatory repayment of the term loan", "% of original", 0.01, "Bank term sheet"],
        ["Excess cash that sweeps the term loan", "%", 1, "Bank term sheet"], ["Tax rate", "%", 0.25, "Tax adviser"],
        ["Holding period, closing to exit", "years", 5, "Fund policy: exit on 31 December 2031"], ["Term loan maturity", "years", 7, "Bank term sheet"],
        ["Revenue 2026", "$m", 240, "Vendor due diligence report, page 12"], ["Capex", "% of revenue", 0.04, "Five-year average"],
        ["Depreciation", "% of revenue", 0.035, "Five-year average"], ["Working capital", "% of revenue growth", 0.10, "Five-year average"],
        ["Step between exit multiples shown", "x", 1, "Presentation"], ["Lowest equity the banks accept", "% of sources", .4, "Bank term sheet"])
    head(a, "A26", "Revenue growth", "Unit", 2026, 2027, 2028, 2029, 2030, 2031, "Source", fill="FFF2CC")
    put(a, "A27", ["1 Management case", "%", None, .08, .08, .07, .07, .06, "Management plan"], ["2 Base case", "%", None, .06, .06, .05, .05, .04, "Deal team"],
        ["3 Downside case", "%", None, .01, -.03, 0, .02, .02, "2020 repeated"], ["Case that is running", "%"])
    head(a, "A32", "EBITDA margin", "Unit", 2026, 2027, 2028, 2029, 2030, 2031, "Source", fill="FFF2CC")
    put(a, "A33", ["1 Management case", "%", None, .205, .21, .215, .22, .22, "Management plan"], ["2 Base case", "%", None, .2, .203, .206, .208, .21, "Deal team"],
        ["3 Downside case", "%", None, .18, .17, .17, .175, .18, "2020 repeated"], ["Case that is running", "%"])
    fill(a, "D30:H30", "=CHOOSE(Case_no,{c}27,{c}28,{c}29)")
    fill(a, "D36:H36", "=CHOOSE(Case_no,{c}33,{c}34,{c}35)")
    look(a, {"A": 52, "B": 20, "D": 14, "I": 22}, {"C5": N1, "C6:C9": X, "C10:C11": PCT, "C12": N1, "C13:C17": PCT, "C20": N1, "C21:C23": PCT, "C24": X, "C25": PCT,
         "D27:H30": PCT, "D33:H36": PCT})
    name(wb, Case_no="Assumptions!$C$4", LTM_EBITDA="Assumptions!$C$5", Entry_multiple="Assumptions!$C$6", Exit_multiple="Assumptions!$C$7", Min_cash="Assumptions!$C$12",
         TL_rate="Assumptions!$C$13", Notes_coupon="Assumptions!$C$14", Sweep="Assumptions!$C$16", Tax_rate="Assumptions!$C$17", Hold_years="Assumptions!$C$18",
         TL_years="Assumptions!$C$19")
    s = wb.create_sheet("Sources & uses")
    title(s, "Sources and uses at closing, $m")
    head(s, "A4", "Uses", "$m", None, "Sources", "$m", "x EBITDA", fill="FFF2CC")
    put(s, "A5", ["Purchase price (enterprise value)", "=LTM_EBITDA*Entry_multiple", None, "Term loan", "=LTM_EBITDA*Assumptions!C8", "=E5/LTM_EBITDA"],
        ["Advisory costs", "=B5*Assumptions!C10", None, "Senior notes", "=LTM_EBITDA*Assumptions!C9", "=E6/LTM_EBITDA"],
        ["Financing fees", "=(E5+E6)*Assumptions!C11", None, "Sponsor equity (the balance)", "=B9-E5-E6", "=E7/LTM_EBITDA"], ["Cash left in the business", "=Min_cash"],
        ["Total uses", "=SUM(B5:B8)", None, "Total sources", "=SUM(E5:E7)", "=E9/LTM_EBITDA"])
    look(s, {"A": 36, "B": 11, "D": 32, "E": 11}, {"B5:B9": N1, "E5:E9": N1, "F5:F9": X}, ["A9:B9", "D9:F9"])
    m = wb.create_sheet("Model")
    title(m, "Operating model and debt, $m", "Years to 31 December. Interest runs on opening balances, so there is no circular reference. Fees are not deducted for tax.")
    head(m, "A4", "Operations", None, 2026, 2027, 2028, 2029, 2030, 2031, fill="FFF2CC")
    put(m, "A5", "Revenue", "EBITDA", "Depreciation", "Term loan interest", "Senior notes interest", "Profit before tax", "Tax", "Capex", "Increase in working capital",
        "Cash flow before debt repayment")
    head(m, "A16", "Term loan", None, 2026, 2027, 2028, 2029, 2030, 2031, fill="FFF2CC")
    put(m, "A17", "Opening balance", "Mandatory repayment", "Cash sweep", "Closing balance")
    head(m, "A22", "Senior notes", None, 2026, 2027, 2028, 2029, 2030, 2031, fill="FFF2CC")
    put(m, "A23", "Opening balance", "Closing balance")
    head(m, "A26", "Cash", None, 2026, 2027, 2028, 2029, 2030, 2031, fill="FFF2CC")
    put(m, "A27", "Opening cash", "Cash flow before debt repayment", "Mandatory repayment", "Cash above the minimum, before the sweep", "Cash sweep", "Closing cash")
    put(m, "C5", ["=Assumptions!C20"], ["=LTM_EBITDA"])
    m["C20"], m["C24"], m["C32"] = "='Sources & uses'!E5", "='Sources & uses'!E6", "='Sources & uses'!B8"
    for r, f in {5: "={p}5*(1+Assumptions!{c}30)", 6: "={c}5*Assumptions!{c}36", 7: "=-{c}5*Assumptions!$C$22", 8: "=-{c}17*TL_rate", 9: "=-{c}23*Notes_coupon",
                 10: "=SUM({c}6:{c}9)", 11: "=-MAX(0,{c}10)*Tax_rate", 12: "=-{c}5*Assumptions!$C$21", 13: "=-({c}5-{p}5)*Assumptions!$C$23",
                 14: "={c}6+{c}8+{c}9+{c}11+{c}12+{c}13", 17: "={p}20", 18: "=-MIN({c}17,$C$20*Assumptions!$C$15)", 19: "=-MIN({c}30*Sweep,{c}17+{c}18)",
                 20: "=SUM({c}17:{c}19)", 23: "={p}24", 24: "={c}23", 27: "={p}32", 28: "={c}14", 29: "={c}18", 30: "=MAX(0,SUM({c}27:{c}29)-Min_cash)", 31: "={c}19",
                 32: "={c}27+{c}28+{c}29+{c}31"}.items():
        fill(m, f"D{r}:H{r}", f)
    look(m, {"A": 42, "B": 3}, {"C5:H14": N1, "C17:H20": N1, "C23:H24": N1, "C27:H32": N1}, ["A14:H14", "A20:H20", "A24:H24", "A32:H32"])
    r = wb.create_sheet("Returns")
    title(r, "What the sponsor gets on 31 December 2031, $m")
    head(r, "A4", "Exit multiple", None, "=Exit_multiple-Assumptions!C24", "=Exit_multiple", "=Exit_multiple+Assumptions!C24", fill="FFF2CC")
    put(r, "A5", "EBITDA in the exit year", "Enterprise value", "Less term loan", "Less senior notes", "Plus cash", "Equity value at exit", "Sponsor equity paid in", "Multiple of money",
        "IRR over the holding period")
    for i, f in enumerate(["=Model!$H$6", "={c}5*{c}4", "=-Model!$H$20", "=-Model!$H$24", "=Model!$H$32", "=SUM({c}6:{c}9)", "='Sources & uses'!$E$7", "={c}10/{c}11",
                           "={c}12^(1/Hold_years)-1"]):
        fill(r, f"C{5 + i}:E{5 + i}", f)
    look(r, {"A": 34, "B": 3}, {"C4:E4": X, "C5:E11": N1, "C12:E12": X, "C13:E13": PCT}, ["A10:E10"])
    k = wb.create_sheet("Checks")
    head(k, "A1", "Test", "Passes", fill="FFF2CC")
    put(k, "A2", ["Equity is as high as the banks ask", "='Sources & uses'!E7/'Sources & uses'!E9>=Assumptions!C25"], ["Term loan never below zero", "=MIN(Model!C20:H20)>=0"],
        ["Cash never below the minimum", "=MIN(Model!C32:H32)>=Min_cash-0.01"], ["Exit falls in the last year of the model", "=Model!C4+Hold_years=Model!H4"],
        ["All pass", "=AND(B2:B5)"])
    look(k, {"A": 42}, {})
    return wb


def lbo_figures():
    debt, notes, cash, rev = 168., 84., 10., 240.
    price = 48 * 9.5
    equity = price * 1.02 + (debt + notes) * .025 + 10 - debt - notes
    for g, mg in zip([.06, .06, .05, .05, .04], [.2, .203, .206, .208, .21]):
        new = rev * (1 + g)
        e, it = new * mg, debt * .09 + notes * .11
        free = e - it - .25 * max(0, e - .035 * new - it) - .04 * new - .1 * (new - rev)
        pay = min(debt, 1.68 + max(0, cash + free - 1.68 - 10))
        debt, cash, rev = debt - pay, cash + free - pay, new
    got = e * 9 - debt - notes + cash
    return {"Sources & uses!E7": equity, "Model!H20": debt, "Model!H32": cash, "Returns!D10": got, "Returns!D12": got / equity, "Returns!D13": (got / equity) ** .2 - 1}


# ---- 3. DCF in French: years down the side, unit in the title, September year end

def dcf():
    wb = Workbook()
    h = wb.active
    h.title = "Hypothèses"
    title(h, "Atelier Morvan SAS : hypothèses d'évaluation", "En milliers d'euros (k€) sauf indication contraire. Exercices clos le 30 septembre.")
    head(h, "A4", "Hypothèse", "Valeur", "Unité", "Source", fill="E2EFDA")
    put(h, "A5", ["Chiffre d'affaires 2026", 42500, "k€", "Comptes annuels au 30 septembre 2026"], ["Taux d'impôt", .25, "%", "Taux normal"],
        ["Taux sans risque", .032, "%", "OAT 10 ans, 30 novembre 2026"], ["Prime de risque du marché", .058, "%", "Étude de l'évaluateur, octobre 2026"],
        ["Bêta", 1.4, "x", "Médiane de cinq comparables cotés"], ["Coût de la dette avant impôt", .05, "%", "Contrat de prêt"],
        ["Part de la dette dans le financement", .25, "%", "Médiane des comparables"], ["Croissance à l'infini", .02, "%", "Objectif d'inflation de la BCE"],
        ["Dette financière", 9800, "k€", "Comptes annuels au 30 septembre 2026"], ["Trésorerie", 3100, "k€", "Comptes annuels au 30 septembre 2026"],
        ["Intérêts minoritaires", 650, "k€", "Comptes annuels au 30 septembre 2026"], ["Actions en circulation", 2000, "milliers", "Registre des mouvements de titres"],
        ["Options attribuées, toutes exerçables", 180, "milliers", "Plan d'options 2023"], ["Prix d'exercice des options", 12, "€", "Plan d'options 2023"],
        ["Besoin en fonds de roulement (BFR)", .14, "% du CA", "Moyenne sur trois ans"], ["Multiple VE / EBITDA des transactions comparables", 8, "x", "Quatre transactions, 2024 à 2026"],
        ["Pas de la sensibilité, CMPC", .01, "%", "Présentation"], ["Pas de la sensibilité, croissance", .005, "%", "Présentation"],
        ["EBITDA 2026", 6400, "k€", "Comptes annuels au 30 septembre 2026"])
    head(h, "A25", "Exercice", "Croissance du CA", "Marge d'EBITDA", "Investissements, % du CA", "Amortissements, % du CA", "Source", fill="E2EFDA")
    put(h, "A26", *[[f"30/09/{y}", g, m, .04, .035, "Plan d'affaires de la direction, novembre 2026"] for y, g, m in
                    ((2027, .05, .152), (2028, .05, .155), (2029, .04, .158), (2030, .035, .16), (2031, .03, .16))])
    look(h, {"A": 50, "B": 18, "C": 16, "D": 26, "E": 26, "F": 44}, {"B5": N0, "B6:B8": PCT, "B10:B12": PCT, "B13:B17": N0, "B19": PCT, "B21:B22": PCT, "B23": N0, "B26:E30": PCT})
    f = wb.create_sheet("Flux")
    title(f, "Flux de trésorerie disponibles, k€", "Une ligne par exercice clos le 30 septembre ; flux actualisés en fin d'exercice")
    head(f, "A4", "Exercice", "Chiffre d'affaires", "EBITDA", "Amortissements", "Résultat d'exploitation", "Impôt", "Investissements", "BFR", "Hausse du BFR",
         "Flux disponible", "Années", "Coefficient d'actualisation", "Valeur actuelle", fill="E2EFDA")
    put(f, "A5", ["2026 réel", "=Hypothèses!B5", "=Hypothèses!B23", None, None, None, None, "=B5*Hypothèses!$B$19"])
    for i in range(5):
        r, q, a = 6 + i, 5 + i, 26 + i
        put(f, f"A{r}", [f"=Hypothèses!A{a}", f"=B{q}*(1+Hypothèses!B{a})", f"=B{r}*Hypothèses!C{a}", f"=B{r}*Hypothèses!E{a}", f"=C{r}-D{r}", f"=E{r}*Hypothèses!$B$6",
                         f"=B{r}*Hypothèses!D{a}", f"=B{r}*Hypothèses!$B$19", f"=H{r}-H{q}", f"=C{r}-F{r}-G{r}-I{r}", f"=ROWS(A$6:A{r})", f"=1/(1+Valorisation!$B$7)^K{r}", f"=J{r}*L{r}"])
    put(f, "A11", ["Total", None, None, None, None, None, None, None, None, "=SUM(J6:J10)", None, None, "=SUM(M6:M10)"])
    look(f, {k: 16 for k in "ABCDEFGHIJKLM"}, {"B5:J11": N0, "L6:L10": "0.000", "M6:M11": N0}, ["A11:M11"])
    v = wb.create_sheet("Valorisation")
    title(v, "De la valeur d'entreprise à la valeur par action", "k€ sauf la valeur par action, en €")
    head(v, "A4", "Coût du capital", "Valeur", "Commentaire", fill="E2EFDA")
    put(v, "A5", ["Coût des fonds propres", "=Hypothèses!B7+Hypothèses!B9*Hypothèses!B8", "Taux sans risque + bêta x prime de risque"],
        ["Coût de la dette après impôt", "=Hypothèses!B10*(1-Hypothèses!B6)"],
        ["Coût moyen pondéré du capital (CMPC)", "=(1-Hypothèses!B11)*B5+Hypothèses!B11*B6", "Chaque coût pondéré par sa part dans le financement"])
    head(v, "A9", "Valeur", "k€", "Commentaire", fill="E2EFDA")
    put(v, "A10", ["Valeur actuelle des flux 2027 à 2031", "=Flux!M11"], ["Valeur terminale à fin 2031", "=Flux!J10*(1+Hypothèses!B12)/(B7-Hypothèses!B12)", "Gordon-Shapiro"],
        ["Valeur terminale actualisée", "=B11*Flux!L10"], ["Valeur d'entreprise", "=B10+B12"], ["Moins la dette financière", "=-Hypothèses!B13"], ["Plus la trésorerie", "=Hypothèses!B14"],
        ["Moins les intérêts minoritaires", "=-Hypothèses!B15"], ["Valeur des fonds propres", "=SUM(B13:B16)"],
        ["Produit de l'exercice des options", "=Hypothèses!B17*Hypothèses!B18", "Encaissé par la société si toutes les options sont exercées"],
        ["Nombre dilué d'actions (milliers)", "=Hypothèses!B16+Hypothèses!B17", "Actions en circulation et options"], ["Valeur par action, diluée (€)", "=(B17+B18)/B19"])
    head(v, "A22", "Recoupement par les transactions", "k€", None, fill="E2EFDA")
    put(v, "A23", ["EBITDA 2026", "=Flux!C5"], ["Valeur d'entreprise par le multiple", "=B23*Hypothèses!B20"], ["Écart avec le DCF", "=B13/B24-1"])
    look(v, {"A": 44, "B": 14, "C": 56}, {"B5:B7": PCT, "B10:B19": N0, "B20": N2, "B23:B24": N0, "B25": PCT}, ["A13:B13", "A17:B17", "A20:B20"])
    s = wb.create_sheet("Sensibilité")
    title(s, "Valeur d'entreprise selon le CMPC et la croissance à l'infini, k€")
    head(s, "A4", "CMPC", "=C4-Hypothèses!$B$22", "=Hypothèses!B12", "=C4+Hypothèses!$B$22", fill="E2EFDA")
    put(s, "A5", ["=A6-Hypothèses!$B$21"], ["=Valorisation!B7"], ["=A6+Hypothèses!$B$21"])
    fill(s, "B5:D7", "=SUMPRODUCT(Flux!$J$6:$J$10/(1+$A{r})^Flux!$K$6:$K$10)+Flux!$J$10*(1+{c}$4)/($A{r}-{c}$4)/(1+$A{r})^Flux!$K$10")
    look(s, {"A": 14}, {"A5:A7": PCT, "B4:D4": PCT, "B5:D7": N0})
    k = wb.create_sheet("Contrôles")
    head(k, "A1", "Contrôle", "Écart", "Résultat", fill="E2EFDA")
    put(k, "A2", ["Le centre de la sensibilité égale la valeur d'entreprise", "=Sensibilité!C6-Valorisation!B13", '=IF(ABS(B2)<0.5,"OK","ERREUR")'],
        ["Croissance à l'infini inférieure au CMPC", "=Valorisation!B7-Hypothèses!B12", '=IF(B3>0,"OK","ERREUR")'],
        ["Options dans la monnaie", "=Valorisation!B20-Hypothèses!B18", '=IF(B4>0,"OK","ERREUR")'])
    look(k, {"A": 56}, {"B2": N2, "B3": PCT, "B4": N2})
    return wb


def dcf_figures():
    w = .75 * (.032 + 1.4 * .058) + .25 * .05 * .75
    rev, ev = 42500., 0.
    for n, (g, m) in enumerate(((.05, .152), (.05, .155), (.04, .158), (.035, .16), (.03, .16)), 1):
        new = rev * (1 + g)
        cf = new * m - .25 * new * (m - .035) - .04 * new - .14 * (new - rev)
        ev, rev = ev + cf / (1 + w) ** n, new
    ev += cf * 1.02 / (w - .02) / (1 + w) ** 5
    return {"Valorisation!B7": w, "Valorisation!B13": ev, "Valorisation!B20": (ev - 9800 + 3100 - 650 + 180 * 12) / 2180, "Sensibilité!C6": ev}


# ---- 4. Merger with accretion: one sheet, inputs on the left, the deal on the right, units in the headings

def merger():
    wb = Workbook()
    m = wb.active
    m.title = "Merger model"
    title(m, "Alder Instruments buys Birch Sensors", "US$ m except per share. Years to 30 June. Typed inputs in blue on the left, the deal on the right.")
    head(m, "A3", "Each company alone", "Alder (buyer)", "Birch (target)", "Source", fill="E4DFEC")
    put(m, "A4", ["Share price, US$", 42, 18, "Close on 11 December 2026"], ["Diluted shares, m", 310, 95, "Annual reports 2026, note on earnings per share"],
        ["Net income FY27", 620, 118, "Consensus, 11 December 2026"], ["Net income FY28", 660, 128, "Consensus, 11 December 2026"], ["Net income FY29", 700, 140, "Consensus, 11 December 2026"],
        ["Book value of equity", 5400, 980, "Annual reports 2026"])
    head(m, "A11", "Offer and financing", "Value", None, "Source", fill="E4DFEC")
    put(m, "A12", ["Premium over the Birch share price", .3, None, "Board paper"], ["Part of the price paid in new Alder shares", .45, None, "Board paper"],
        ["Interest on the new debt", .06, None, "Bank commitment letter"], ["Deal costs, US$ m, paid with new debt", 45, None, "Adviser quotes"], ["Tax rate", .24, None, "Tax adviser"],
        ["Full yearly synergies before tax, US$ m", 90, None, "Integration plan"], ["Excess price given to intangibles", .25, None, "Valuer's first view"],
        ["Life of the intangibles, years", 10, None, "Valuer's first view"],
        ["New debt the bank has committed, US$ m", 1500, None, "Bank commitment letter"], ["New shares allowed without a vote, part of old shares", .2, None, "Listing rules"])
    head(m, "F3", "The deal, US$ m", "Value", fill="E4DFEC")
    put(m, "F4", ["Offer price for one Birch share, US$", "=C4*(1+B12)"], ["Price for all Birch equity", "=G4*C5"], ["Paid in new Alder shares", "=G5*B13"],
        ["New Alder shares issued, m", "=G6/B4"], ["New debt (cash part and deal costs)", "=G5-G6+B15"], ["Price above book value", "=G5-C9"], ["Intangibles recognised", "=G9*B18"],
        ["Deferred tax on the intangibles", "=G10*B16"], ["Goodwill", "=G9-G10+G11"])
    head(m, "F14", "Accretion, US$ m", "FY27", "FY28", "FY29", fill="E4DFEC")
    put(m, "F15", ["Part of the synergies reached in the year", .3, .7, 1], ["Net income of Alder"], ["Net income of Birch"], ["Synergies after tax"],
        ["Interest on the new debt after tax"], ["Amortisation of intangibles after tax"], ["Combined net income"], ["Combined diluted shares, m"], ["Combined earnings per share, US$"],
        ["Alder earnings per share alone, US$"], ["Accretion (dilution)"])
    for i, c in enumerate("GHI"):
        put(m, f"{c}16", [f"=$B${6 + i}"], [f"=$C${6 + i}"])
    for r, f in {18: "=$B$17*{c}15*(1-$B$16)", 19: "=-$G$8*$B$14*(1-$B$16)", 20: "=-$G$10/$B$19*(1-$B$16)", 21: "=SUM({c}16:{c}20)", 22: "=$B$5+$G$7", 23: "={c}21/{c}22",
                 24: "={c}16/$B$5", 25: "={c}23/{c}24-1"}.items():
        fill(m, f"G{r}:I{r}", f)
    put(m, "J15", ["Integration plan"])
    head(m, "F28", "Checks", "Result", fill="E4DFEC")
    put(m, "F29", ["New debt is within what the bank has committed", "=G8<=B20"], ["New shares need no vote of the Alder shareholders", "=G7/B5<=B21"])
    look(m, {"A": 44, "B": 14, "C": 14, "D": 44, "E": 3, "F": 60, "G": 12, "H": 12, "I": 12}, {"B4:C4": N2, "B5:C9": N0, "B12:B14": PCT, "B16": PCT, "B18": PCT, "B21": PCT, "G4": N2, "G5:G12": N1,
         "G15:I15": "0%", "G16:I22": N1, "G23:I24": "0.000", "G25:I25": PCT}, ["F21:I21", "F25:I25"])
    return wb


def merger_figures():
    price = 18 * 1.3 * 95
    new, debt, amort = price * .45 / 42, price * .55 + 45, (price - 980) * .25 / 10
    out = {"Merger model!G7": new, "Merger model!G12": (price - 980) * (1 - .25 * .76)}
    for c, a, b, s in (("G", 620, 118, .3), ("H", 660, 128, .7), ("I", 700, 140, 1)):
        eps = (a + b + .76 * (90 * s - debt * .06 - amort)) / (310 + new)
        out[f"Merger model!{c}25"] = eps / (a / 310) - 1
    return out


# ---- 5. Cap table with rounds and an exit waterfall: totals above, holders down, three exits side by side

def cap_table():
    wb = Workbook()
    r = wb.active
    r.title = "Rounds"
    title(r, "Solace Robotics: financing rounds", "Amounts in euros, shares in units")
    head(r, "A4", "Round", "Unit", "Seed", "Series A", "Series B", "Source", fill="FCE4D6")
    put(r, "A5", ["Pre-money value", "€", 6000000, 24000000, 90000000, "Subscription agreements"], ["New money", "€", 2000000, 8000000, 30000000, "Subscription agreements"],
        ["Post-money value", "€"], ["New options added to the pool before the round", "shares", 600000, 700000, 900000, "Subscription agreements"],
        ["Fully diluted shares before the round, with options and pool", "shares", "='Cap table'!C5+C8", "=SUM('Cap table'!C5:D5)+D8", "=SUM('Cap table'!C5:E5)+E8"],
        ["Price per share (pre-money value over fully diluted shares)", "€"], ["New shares for the new money", "shares"],
        ["Of the new money: Birchline Ventures", "€", 0, 8000000, 5000000, "Subscription agreements"], ["Of the new money: Cobalt Growth", "€", 0, 0, 25000000, "Subscription agreements"],
        ["Kind of share", None, "Ordinary", "Preferred A", "Preferred B", "Articles of association"], ["Liquidation preference, not participating", "x new money", None, 1, 1, "Articles, section 6"],
        ["Rank of the preference on an exit", None, None, "Second", "First", "Articles, section 6: Series B is paid before Series A"])
    fill(r, "C7:E7", "={c}5+{c}6")
    fill(r, "C10:E10", "={c}5/{c}9")
    fill(r, "C11:E11", "={c}6/{c}10")
    look(r, {"A": 58, "B": 13, "C": 14, "D": 14, "E": 14, "F": 52}, {"C5:E9": N0, "C10:E10": "0.0000", "C11:E13": N0})
    t = wb.create_sheet("Cap table")
    title(t, "Shares issued in each round", "The total stands above the holders")
    head(t, "A4", "Holder", "Kind", "Founding", "Seed", "Series A", "Series B", "Fully diluted", "Share", "Source", fill="FCE4D6")
    put(t, "A5", ["All holders", None], ["Ilse Brandt, founder", "Ordinary", 5000000, None, None, None, None, None, "Share register"],
        ["Tomas Reyes, founder", "Ordinary", 3000000, None, None, None, None, None, "Share register"], ["Options granted, nominal exercise price", "Options", 400000, None, None, None, None, None, "Option register"],
        ["Options not granted", "Pool", None, "=Rounds!C8", "=Rounds!D8", "=Rounds!E8"], ["Nordlys Angels", "Ordinary", None, "=Rounds!C11"],
        ["Birchline Ventures", "Preferred A", None, None, "=Rounds!D12/Rounds!D10"], ["Birchline Ventures", "Preferred B", None, None, None, "=Rounds!E12/Rounds!E10"],
        ["Cobalt Growth", "Preferred B", None, None, None, "=Rounds!E13/Rounds!E10"])
    fill(t, "C5:G5", "=SUM({c}6:{c}13)")
    fill(t, "G6:G13", "=SUM(C{r}:F{r})")
    fill(t, "H5:H13", "=G{r}/$G$5")
    look(t, {"A": 40, "B": 13, **{k: 13 for k in "CDEFG"}, "I": 18}, {"C5:G13": N0, "H5:H13": PCT}, ["A5:H5"])
    e = wb.create_sheet("Exit")
    title(e, "Who gets what on an exit, €", "Options not granted lapse. Each preferred class takes its preference or converts, whichever pays more.")
    head(e, "A4", "Exit", "Unit", "Low", "Middle", "High", "Source", fill="FCE4D6")
    put(e, "A5", ["Enterprise value", "€", 40000000, 100000000, 300000000, "Board discussion, November 2026"], ["Net debt at the exit", "€", 6000000, 6000000, 6000000, "Forecast of 30 November 2026"],
        ["Deal costs", "% of enterprise value", .02, .02, .02, "Adviser quote"], ["Proceeds for the shareholders", "€"], None, ["Preference of Series B", "€"], ["Preference of Series A", "€"],
        ["Ordinary shares and granted options", "shares"], ["Series A shares", "shares"], ["Series B shares", "shares"], None, ["Series A converts (1 yes, 0 no)", None],
        ["Series B converts (1 yes, 0 no)", None], None, ["Preference paid to Series B, which ranks first", "€"], ["Preference paid to Series A, from what is left", "€"],
        ["Left for ordinary and converted shares", "€"], ["Shares that take part", "shares"], ["Value of one ordinary share", "€"])
    head(e, "A25", "Paid to", "Unit", "Low", "Middle", "High", fill="FCE4D6")
    put(e, "A26", *[[n, "€"] for n in ("All holders", "Ilse Brandt", "Tomas Reyes", "Holders of granted options", "Nordlys Angels", "Birchline Ventures", "Cobalt Growth")])
    b_part = "({c}$19*Rounds!$E${n}/Rounds!$E$6+{c}$17*'Cap table'!$G${g}*{c}$23)"
    for k, f in {8: "={c}5*(1-{c}7)-{c}6", 10: "=Rounds!$E$6*Rounds!$E$15", 11: "=Rounds!$D$6*Rounds!$D$15", 12: "=SUM('Cap table'!$G$6:$G$8)+'Cap table'!$G$10", 13: "='Cap table'!$G$11",
                 14: "=SUM('Cap table'!$G$12:$G$13)", 16: "=IF(({c}8-{c}10)/({c}12+{c}13)>{c}11/{c}13,1,0)", 17: "=IF({c}8/({c}12+{c}13+{c}14)>{c}10/{c}14,1,0)",
                 19: "=IF({c}17=1,0,MIN({c}8,{c}10))", 20: "=IF({c}16=1,0,MIN({c}8-{c}19,{c}11))", 21: "={c}8-{c}19-{c}20", 22: "={c}12+{c}16*{c}13+{c}17*{c}14", 23: "={c}21/{c}22",
                 26: "=SUM({c}27:{c}32)", 27: "='Cap table'!$G$6*{c}$23", 28: "='Cap table'!$G$7*{c}$23", 29: "='Cap table'!$G$8*{c}$23", 30: "='Cap table'!$G$10*{c}$23",
                 31: "={c}$20+{c}$16*{c}$13*{c}$23+" + b_part.replace("{n}", "12").replace("{g}", "12"),
                 32: "=" + b_part.replace("{n}", "13").replace("{g}", "13")}.items():
        fill(e, f"C{k}:E{k}", f)
    look(e, {"A": 48, "B": 20, "C": 14, "D": 14, "E": 14, "F": 34}, {"C5:E6": N0, "C7:E7": PCT, "C8:E14": N0, "C19:E22": N0, "C23:E23": N2, "C26:E32": N0}, ["A8:E8", "A26:E26"])
    k = wb.create_sheet("Checks")
    head(k, "A1", "Check", "Low", "Middle", "High", fill="FCE4D6")
    k["A2"], k["A3"] = "Payments add to the proceeds", "Money of the investors adds to the rounds"
    for a, b in zip("BCD", "CDE"):
        k[f"{a}2"] = f'=IF(ABS(Exit!{b}26-Exit!{b}8)<1,"OK","ERROR")'
    k["B3"] = '=IF(SUM(Rounds!D12:E13)=SUM(Rounds!D6:E6),"OK","ERROR")'
    look(k, {"A": 44}, {})
    return wb


def cap_table_figures():
    pool, held, price = 0, 8400000., []
    for pre, new, add in ((6e6, 2e6, 6e5), (24e6, 8e6, 7e5), (90e6, 30e6, 9e5)):
        pool += add
        price.append(pre / (held + pool))
        held += new / price[-1]
    a, b = 8e6 / price[1], 30e6 / price[2]
    common = held - a - b
    out = {"Rounds!D10": price[1], "Rounds!E10": price[2], "Cap table!H13": 25e6 / price[2] / (held + pool)}
    for c, ev in (("C", 40e6), ("D", 100e6), ("E", 300e6)):
        net = ev * .98 - 6e6

        def pay(ca, cb):                                     # what A and B get for a pair of choices
            pb = 0 if cb else min(net, 30e6)
            pa = 0 if ca else min(net - pb, 8e6)
            each = (net - pa - pb) / (common + ca * a + cb * b)
            return (a * each if ca else pa), (b * each if cb else pb), each
        stable = [s for s in ((0, 0), (1, 0), (0, 1), (1, 1)) if pay(*s)[0] >= pay(1 - s[0], s[1])[0] and pay(*s)[1] >= pay(s[0], 1 - s[1])[1]]
        ga, gb, each = pay(*stable[-1])
        out |= {f"Exit!{c}31": ga + gb / 6, f"Exit!{c}32": gb * 5 / 6, f"Exit!{c}27": 5e6 * each}
    return out


# ---- 6. Three linked statements: £000 in the titles, two years of history, IFRS names, March year end, interest on the average

def statements():
    wb = Workbook()
    a = wb.active
    a.title = "Assumptions"
    years = ["FY25 actual", "FY26 actual", "FY27", "FY28", "FY29", "FY30"]
    title(a, "Penhallow Foods plc: forecast assumptions", "Financial years to 31 March. £000 means thousands of pounds.")
    head(a, "A4", "Driver", "Unit", *years, "Source", fill="D9E1F2")
    n = [None, None]
    put(a, "A5", ["Revenue growth", "%", *n, .06, .05, .04, .04, "Budget FY27, then market growth plus 1%"], ["Cost of sales", "% of revenue", *n, .648, .645, .643, .64, "Budget FY27; supplier contracts"],
        ["Operating costs before depreciation", "% of revenue", *n, .226, .225, .224, .224, "Budget FY27"], ["Depreciation", "% of opening property, plant and equipment", *n, .1, .1, .1, .1, "Accounting policy"],
        ["Capital expenditure", "£000", *n, 2600, 5000, 2200, 2200, "Board plan: new bakery line in FY28"], ["Receivable days, on revenue", "days", *n, 45, 45, 45, 45, "FY26 actual: 45"],
        ["Inventory days, on cost of sales", "days", *n, 40, 40, 39, 39, "FY26 actual: 40"], ["Payable days, on cost of sales", "days", *n, 40, 40, 40, 40, "FY26 actual: 40"],
        ["Tax rate", "%", *n, .25, .25, .25, .25, "UK main rate"], ["Interest rate, on the average of opening and closing borrowings", "%", *n, .06, .06, .06, .06, "Facility agreement"],
        ["New loan drawn", "£000", *n, 0, 3000, 0, 0, "Facility agreement: £3.0m for the bakery line, drawn in FY28"], ["Loans repaid", "£000", *n, 900, 900, 1400, 1400, "Facility agreement, schedule 2"],
        ["Dividends", "% of profit", *n, .35, .35, .35, .35, "Dividend policy"], ["Days in the year", "days", *n, 365, 366, 365, 365, "Calendar"])
    look(a, {"A": 58, "B": 40, **{k: 12 for k in "CDEFGH"}, "I": 58}, {"E5:H8": PCT, "E9:H9": N0, "E10:H12": "0", "E13:H14": PCT, "E15:H16": N0, "E17:H17": PCT})
    i = wb.create_sheet("Income statement")
    title(i, "Consolidated income statement, £000", "Costs in brackets")
    head(i, "A4", "Year to 31 March", None, *years, fill="D9E1F2")
    put(i, "A5", ["Revenue", None, 45500, 48000], ["Cost of sales", None, -29900, -31200], ["Gross profit"], ["Operating costs before depreciation", None, -10400, -10900],
        ["Depreciation", None, -1500, -1600], ["Operating profit"], ["Finance costs", None, -560, -540], ["Profit before tax"], ["Income tax", None, -785, -940], ["Profit for the year"])
    fill(i, "C7:H7", "={c}5+{c}6")
    fill(i, "C10:H10", "=SUM({c}7:{c}9)")
    fill(i, "C12:H12", "={c}10+{c}11")
    fill(i, "C14:H14", "={c}12+{c}13")
    for r, f in {5: "={p}5*(1+Assumptions!{c}5)", 6: "=-{c}5*Assumptions!{c}6", 8: "=-{c}5*Assumptions!{c}7", 9: "=-'Balance sheet'!{p}5*Assumptions!{c}8",
                 11: "=-AVERAGE('Balance sheet'!{p}15,'Balance sheet'!{c}15)*Assumptions!{c}14", 13: "=-MAX(0,{c}12)*Assumptions!{c}13"}.items():
        fill(i, f"E{r}:H{r}", f)
    look(i, {"A": 38, "B": 3, **{k: 12 for k in "CDEFGH"}}, {"C5:H14": N0}, [f"A{r}:H{r}" for r in (7, 10, 12, 14)])
    put(i, "I4", ["Source for FY25 and FY26"], *[["Audited accounts" if k in (5, 6, 8, 9, 11, 13) else None] for k in range(5, 14)])
    b = wb.create_sheet("Balance sheet")
    title(b, "Consolidated statement of financial position, £000")
    head(b, "A4", "At 31 March", None, *years, fill="D9E1F2")
    put(b, "A5", ["Property, plant and equipment", None, 15200, 16000], ["Inventories", None, 3280, 3420], ["Trade receivables", None, 5600, 5920], ["Cash and cash equivalents", None, 1640, 2360],
        ["Total assets"], None, ["Share capital", None, 5000, 5000], ["Retained earnings", None, 7600, 9480], ["Total equity"], None, ["Borrowings", None, 9100, 9000],
        ["Trade payables", None, 3260, 3420], ["Other payables", None, 760, 800], ["Total liabilities"], None, ["Total equity and liabilities"])
    fill(b, "C9:H9", "=SUM({c}5:{c}8)")
    fill(b, "C13:H13", "=SUM({c}11:{c}12)")
    fill(b, "C18:H18", "=SUM({c}15:{c}17)")
    fill(b, "C20:H20", "={c}13+{c}18")
    for r, f in {5: "={p}5+Assumptions!{c}9+'Income statement'!{c}9", 6: "=-'Income statement'!{c}6*Assumptions!{c}11/Assumptions!{c}18",
                 7: "='Income statement'!{c}5*Assumptions!{c}10/Assumptions!{c}18", 8: "='Cash flow'!{c}20", 11: "={p}11", 12: "={p}12+'Income statement'!{c}14+'Cash flow'!{c}16",
                 15: "={p}15+Assumptions!{c}15-Assumptions!{c}16", 16: "=-'Income statement'!{c}6*Assumptions!{c}12/Assumptions!{c}18", 17: "={p}17"}.items():
        fill(b, f"E{r}:H{r}", f)
    look(b, {"A": 38, "B": 3, **{k: 12 for k in "CDEFGH"}}, {"C5:H20": N0}, [f"A{r}:H{r}" for r in (9, 13, 18, 20)])
    put(b, "I4", ["Source for FY25 and FY26"], *[["Audited accounts" if k in (5, 6, 7, 8, 11, 12, 15, 16, 17) else None] for k in range(5, 18)])
    put(b, "A22", ["Other payables are held at the FY26 level."])
    c = wb.create_sheet("Cash flow")
    title(c, "Consolidated statement of cash flows, £000", "FY26 is worked out from the two audited balance sheets")
    head(c, "A4", "Year to 31 March", None, *years, fill="D9E1F2")
    put(c, "A5", "Profit for the year", "Depreciation", "Change in inventories", "Change in trade receivables", "Change in trade payables", "Change in other payables", "Cash from operations",
        "Capital expenditure", None, "New loan drawn", "Loans repaid", "Dividends paid", "Cash from financing", "Change in cash", "Opening cash", "Closing cash")
    for r, f in {5: "='Income statement'!{c}14", 6: "=-'Income statement'!{c}9", 7: "='Balance sheet'!{p}6-'Balance sheet'!{c}6", 8: "='Balance sheet'!{p}7-'Balance sheet'!{c}7",
                 9: "='Balance sheet'!{c}16-'Balance sheet'!{p}16", 10: "='Balance sheet'!{c}17-'Balance sheet'!{p}17", 11: "=SUM({c}5:{c}10)", 17: "=SUM({c}14:{c}16)",
                 18: "={c}11+{c}12+{c}17", 19: "='Balance sheet'!{p}8", 20: "={c}18+{c}19"}.items():
        fill(c, f"D{r}:H{r}", f)
    put(c, "D12", ["='Balance sheet'!C5-'Balance sheet'!D5-D6"])
    c["D15"], c["D16"] = "='Balance sheet'!D15-'Balance sheet'!C15", "='Balance sheet'!D12-'Balance sheet'!C12-D5"
    fill(c, "E12:H12", "=-Assumptions!{c}9")
    fill(c, "E14:H14", "=Assumptions!{c}15")
    fill(c, "E15:H15", "=-Assumptions!{c}16")
    fill(c, "E16:H16", "=-'Income statement'!{c}14*Assumptions!{c}17")
    look(c, {"A": 38, "B": 3, **{k: 12 for k in "CDEFGH"}}, {"D5:H20": N0}, [f"A{r}:H{r}" for r in (11, 17, 18, 20)])
    r = wb.create_sheet("Ratios")
    title(r, "Ratios for the bank", "Net debt is borrowings less cash")
    head(r, "A4", "At or for the year to 31 March", "Unit", *years, fill="D9E1F2")
    put(r, "A5", ["EBITDA", "£000"], ["Net debt", "£000"], ["Net debt to EBITDA", "x"], ["Interest cover (operating profit over finance costs)", "x"], ["Return on capital employed", "%"])
    for k, f in {5: "='Income statement'!{c}10-'Income statement'!{c}9", 6: "='Balance sheet'!{c}15-'Balance sheet'!{c}8", 7: "={c}6/{c}5", 8: "=-'Income statement'!{c}10/'Income statement'!{c}11",
                 9: "='Income statement'!{c}10/('Balance sheet'!{c}13+'Balance sheet'!{c}15)"}.items():
        fill(r, f"C{k}:H{k}", f)
    look(r, {"A": 50, **{x: 12 for x in "CDEFGH"}}, {"C5:H6": N0, "C7:H8": X, "C9:H9": PCT})
    k = wb.create_sheet("Checks")
    title(k, "Checks: every difference is nil, £000")
    head(k, "A4", "Difference", None, *years, fill="D9E1F2")
    put(k, "A5", ["Assets less equity and liabilities"], ["Cash is never overdrawn (shortfall)"])
    fill(k, "C5:H5", "=ROUND('Balance sheet'!{c}9-'Balance sheet'!{c}20,2)")
    fill(k, "C6:H6", "=MAX(0,-'Balance sheet'!{c}8)")
    look(k, {"A": 38}, {})
    return wb


def statements_figures():
    rev, ppe, inv, rec, cash, re_, debt, pay = 48000., 16000., 3420., 5920., 2360., 9480., 9000., 3420.
    out = {"Cash flow!D20": 2360}
    for i, c in enumerate("EFGH"):
        days = [365, 366, 365, 365][i]
        rev *= 1 + [.06, .05, .04, .04][i]
        cos, dep = rev * [.648, .645, .643, .64][i], ppe * .1
        ebit = rev - cos - rev * [.226, .225, .224, .224][i] - dep
        owed = debt + [0, 3000, 0, 0][i] - [900, 900, 1400, 1400][i]
        fin = (debt + owed) / 2 * .06
        profit = (ebit - fin) * .75
        capex = [2600, 5000, 2200, 2200][i]
        inv2, rec2, pay2 = cos * [40, 40, 39, 39][i] / days, rev * 45 / days, cos * 40 / days
        cash += profit * .65 + dep - capex - (inv2 - inv) - (rec2 - rec) + (pay2 - pay) + owed - debt
        ppe, re_, debt, inv, rec, pay = ppe + capex - dep, re_ + profit * .65, owed, inv2, rec2, pay2
        out |= {f"Income statement!{c}14": profit, f"Balance sheet!{c}8": cash, f"Balance sheet!{c}9": ppe + inv + rec + cash, f"Balance sheet!{c}20": 5000 + re_ + debt + pay + 800,
                f"Ratios!{c}7": (debt - cash) / (ebit + dep)}
    return out


# ---- 7. Budget against actual, in Arabic: right to left, totals above, months across, nine months gone

MONTHS_AR = "البيانات الشهرية"
BUDGET = {"units": [42, 40, 46, 38, 44, 45, 41, 39, 47, 48, 50, 53], "price": [25] * 6 + [26] * 6, "goods": [630, 600, 690, 570, 660, 675, 640, 608, 733, 749, 780, 827], "pay": [180] * 12,
          "rent": [45] * 12, "marketing": [30, 30, 50, 60, 30, 30, 30, 30, 50, 60, 60, 60], "transport": [42, 40, 46, 38, 44, 45, 41, 39, 47, 48, 50, 53]}
ACTUAL = {"units": [40, 41, 44, 39, 42, 43, 40, 37, 45], "price": [25, 25, 24.5, 24.5, 25, 25, 25.5, 25.5, 25.5], "goods": [610, 625, 668, 594, 645, 661, 639, 590, 719],
          "pay": [181, 183, 186, 188, 190, 190, 194, 196, 197], "rent": [45, 45, 45, 45, 45, 45, 48, 48, 48], "marketing": [28, 25, 41, 52, 26, 24, 27, 22, 40], "transport": [43, 45, 49, 44, 48, 50, 47, 44, 54]}
LINES_AR = {"goods": "تكلفة البضاعة", "pay": "الرواتب", "rent": "الإيجار", "marketing": "التسويق", "transport": "النقل"}


def budget():
    wb = Workbook()
    d = wb.active
    d.title = MONTHS_AR
    title(d, "شركة الواحة للتوزيع: البيانات الشهرية لسنة 2026", "بآلاف الريالات، والكمية بآلاف الوحدات، والسعر بالريال للوحدة")
    for top, what, book, src in ((4, "الموازنة", BUDGET, "الموازنة المعتمدة من مجلس الإدارة، ديسمبر 2025"), (14, "الفعلي", ACTUAL, "ميزان المراجعة، سبتمبر 2026")):
        head(d, f"A{top}", what, *range(1, 13), "المجموع", "المصدر", fill="F2DCDB")
        for r, (key, label) in enumerate([("units", "الكمية المباعة"), ("price", "سعر البيع"), (None, "الإيرادات"), *LINES_AR.items()], top + 1):
            d[f"A{r}"] = label
            if key:
                put(d, f"B{r}", book[key])
                d[f"O{r}"] = src
        last = "M" if top == 4 else "J"
        fill(d, f"B{top + 3}:{last}{top + 3}", f"={{c}}{top + 1}*{{c}}{top + 2}")
        fill(d, f"N{top + 1}:N{top + 8}", "=SUM(B{r}:M{r})")
        d[f"N{top + 2}"] = f"=N{top + 3}/N{top + 1}"
    look(d, {"A": 20, "N": 12, "O": 46}, {"B5:N5": N1, "B6:N6": N2, "B7:N12": N0, "B15:N15": N1, "B16:N16": N2, "B17:N22": N0})
    v = wb.create_sheet("الموازنة والفعلي")
    v["A1"] = "الموازنة مقابل الفعلي حتى نهاية سبتمبر 2026، بآلاف الريالات"
    v["A1"].font, v["A1"].alignment = Font(bold=True, size=14), Alignment(horizontal="center")
    v.merge_cells("A1:H1")
    put(v, "A2", ["عدد الأشهر الفعلية", 9, "الانحراف الموجب في صالح الشركة: إيراد أعلى من الموازنة أو تكلفة أقل منها"])
    head(v, "A4", "البند", "موازنة الأشهر الفعلية", "الفعلي", "الانحراف", "الانحراف %", "موازنة السنة", "توقع السنة (فعلي ثم موازنة الأشهر الباقية)", "انحراف السنة", fill="F2DCDB")
    put(v, "A5", "الربح التشغيلي", "الإيرادات", "إجمالي التكاليف", *LINES_AR.values())
    m = f"'{MONTHS_AR}'!"
    for r, src in ((6, 7), *((r, r) for r in range(8, 13))):
        put(v, f"B{r}", [f'=SUMIF({m}$B$4:$M$4,"<="&$B$2,{m}$B{src}:$M{src})', f"={m}N{src + 10}", None, None, f"={m}N{src}",
                         f'=C{r}+SUMIF({m}$B$4:$M$4,">"&$B$2,{m}$B{src}:$M{src})'])
    for c in "BCFG":
        fill(v, f"{c}7", "=SUM({c}8:{c}12)")
        fill(v, f"{c}5", "={c}6-{c}7")
    fill(v, "D5:D6", "=C{r}-B{r}")
    fill(v, "D7:D12", "=B{r}-C{r}")
    fill(v, "E5:E12", "=D{r}/B{r}")
    fill(v, "H5:H6", "=G{r}-F{r}")
    fill(v, "H7:H12", "=F{r}-G{r}")
    look(v, {"A": 20, **{c: 18 for c in "BCDEFGH"}}, {"B5:D12": N0, "E5:E12": PCT, "F5:H12": N0}, ["A5:H5", "A7:H7"])
    s = wb.create_sheet("تحليل الإيرادات")
    title(s, "انحراف الإيرادات: الكمية والسعر", "بآلاف الريالات، الأشهر الفعلية فقط")
    head(s, "A4", "البند", "الموازنة", "الفعلي", fill="F2DCDB")
    put(s, "A5", ["الكمية، بآلاف الوحدات", f"=SUMIF({m}B4:M4,\"<=\"&'الموازنة والفعلي'!B2,{m}B5:M5)", f"={m}N15"], ["الإيرادات", f"=SUMIF({m}B4:M4,\"<=\"&'الموازنة والفعلي'!B2,{m}B7:M7)", f"={m}N17"],
        ["متوسط السعر، بالريال", "=B6/B5", "=C6/C5"], None, ["أثر الكمية", "=(C5-B5)*B7"], ["أثر السعر", "=(C7-B7)*C5"], ["انحراف الإيرادات", "=B9+B10"])
    look(s, {"A": 28, "B": 14, "C": 14}, {"B5:C5": N1, "B6:C6": N0, "B7:C7": N2, "B9:B11": N1}, ["A11:B11"])
    k = wb.create_sheet("التحقق")
    head(k, "A1", "الاختبار", "في النموذج", "للمقارنة", "الفرق", "النتيجة", "المصدر", fill="F2DCDB")
    put(k, "A2", ["انحراف الإيرادات في الجدول وفي التحليل", "='الموازنة والفعلي'!D6", "='تحليل الإيرادات'!B11"],
        ["الإيرادات الفعلية وميزان المراجعة", "='الموازنة والفعلي'!C6", 9294.5, None, None, "ميزان المراجعة، سبتمبر 2026"])
    fill(k, "D2:D3", "=B{r}-C{r}")
    fill(k, "E2:E3", '=IF(ABS(D{r})<0.01,"سليم","خطأ")')
    look(k, {"A": 44, "B": 14, "C": 14, "F": 30}, {"B2:D3": N1})
    for ws in wb.worksheets:
        ws.sheet_view.rightToLeft = True
    return wb


def budget_figures():
    b9 = {k: v[:9] for k, v in BUDGET.items()}
    rev = lambda x: sum(u * p for u, p in zip(x["units"], x["price"]))
    cost = lambda x: sum(sum(x[k]) for k in LINES_AR)
    profit = lambda x: rev(x) - cost(x)
    rest = {k: v[9:] for k, v in BUDGET.items()}
    s = "الموازنة والفعلي!"
    return {s + "B6": rev(b9), s + "C6": rev(ACTUAL), s + "D5": profit(ACTUAL) - profit(b9), s + "D9": sum(b9["pay"]) - sum(ACTUAL["pay"]), s + "F5": profit(BUDGET),
            s + "G5": profit(ACTUAL) + profit(rest), s + "H7": cost(BUDGET) - cost(ACTUAL) - cost(rest),
            "تحليل الإيرادات!B9": (sum(ACTUAL["units"]) - sum(b9["units"])) * rev(b9) / sum(b9["units"])}


# ---- 8. Thirteen-week cash forecast: one row a week, built from the open invoices and a payment calendar

INVOICES = [("4101", "Dalby Hotels", date(2026, 11, 20), 64, 30, 15, "Open"), ("4107", "Marsh Catering", date(2026, 11, 27), 38.5, 45, 7, "Open"), ("4112", "Orrin Airports", date(2026, 12, 1), 120, 45, 10, "Open"),
            ("4115", "Fenwick Schools", date(2026, 12, 4), 27, 30, 5, "In dispute"), ("4118", "Dalby Hotels", date(2026, 12, 11), 71, 30, 15, "Open"), ("4121", "Lowell Clinics", date(2026, 12, 14), 44, 30, 0, "Open"),
            ("4126", "Orrin Airports", date(2026, 12, 15), 135, 45, 10, "Open"), ("4130", "Marsh Catering", date(2026, 12, 18), 36, 45, 7, "Open"), ("4133", "Penrose Museums", date(2026, 12, 22), 58, 60, 6, "Open"),
            ("4138", "Lowell Clinics", date(2026, 12, 28), 47, 30, 0, "Open"), ("4140", "Orrin Airports", date(2026, 12, 30), 110, 45, 5, "Open")]
PAYMENTS = [(date(2027, 1, 11), "Rent", "Workshop, January", 24), (date(2027, 1, 14), "Tax", "Payroll tax, December", 31), (date(2027, 1, 20), "Suppliers", "Linen and chemicals", 150), (date(2027, 1, 29), "Wages", "January", 165),
            (date(2027, 2, 1), "Rent", "Workshop, February", 24), (date(2027, 2, 12), "Tax", "Payroll tax, January", 31), (date(2027, 2, 17), "Suppliers", "Linen and chemicals", 150), (date(2027, 2, 26), "Wages", "February", 165),
            (date(2027, 2, 26), "Loan", "Quarterly instalment and interest", 45), (date(2027, 3, 1), "Rent", "Workshop, March", 24), (date(2027, 3, 12), "Tax", "Payroll tax, February", 31),
            (date(2027, 3, 18), "Suppliers", "Linen and chemicals", 155), (date(2027, 3, 30), "Wages", "March", 165), (date(2027, 3, 31), "Tax", "VAT for the quarter", 142)]
SALES = [52, 54, 55, 57, 58, 60, 60, 62, 63, 64, 65, 66, 68]


def weeks():
    wb = Workbook()
    f = wb.active
    f.title = "13 weeks"
    title(f, "Brightwater Laundry: cash forecast for 13 weeks, €000", "Weeks run from Monday to Sunday. Only money that is contracted or invoiced is counted.")
    head(f, "A4", "Week", "From", "To", "Opening cash", "From open invoices", "From new sales", "Total receipts", "Wages", "Suppliers", "Rent", "Tax", "Loan", "Total payments", "Net cash flow",
         "Closing cash", "Undrawn bank facility", "Cash and undrawn facility", "Room over the minimum", fill="DDEBF7")
    f["B5"], f["D5"] = "=Assumptions!B4", "=Assumptions!B5"
    fill(f, "A5:A17", "=ROWS(B$5:B{r})")
    fill(f, "B6:B17", "=C{q}+1")
    fill(f, "C5:C17", "=B{r}+6")
    fill(f, "D6:D17", "=O{q}")
    fill(f, "E5:E17", '=SUMIFS(Invoices!$D$5:$D$15,Invoices!$G$5:$G$15,">="&$B{r},Invoices!$G$5:$G$15,"<="&$C{r},Invoices!$H$5:$H$15,"Open")')
    fill(f, "F5:F17", "=IF(A{r}>Assumptions!$B$9,INDEX(Assumptions!$B$16:$B$28,A{r}-Assumptions!$B$9),0)*(1-Assumptions!$B$10)")
    fill(f, "G5:G17", "=E{r}+F{r}")
    for c in "HIJKL":
        fill(f, f"{c}5:{c}17", '=SUMIFS(Payments!$D$5:$D$18,Payments!$B$5:$B$18,{c}$4,Payments!$A$5:$A$18,">="&$B{r},Payments!$A$5:$A$18,"<="&$C{r})')
    fill(f, "M5:M17", "=SUM(H{r}:L{r})")
    fill(f, "N5:N17", "=G{r}-M{r}")
    fill(f, "O5:O17", "=D{r}+N{r}")
    fill(f, "P5:P17", "=Assumptions!$B$7-Assumptions!$B$8")
    fill(f, "Q5:Q17", "=O{r}+P{r}")
    fill(f, "R5:R17", "=Q{r}-Assumptions!$B$6")
    put(f, "A18", ["Quarter", None, None, "=D5"])
    fill(f, "E18:N18", "=SUM({c}5:{c}17)")
    put(f, "O18", ["=O17"])
    look(f, {k: 12 for k in "ABCDEFGHIJKLMNOPQR"}, {"B5:C17": DAY, "D5:R18": N1}, ["A18:R18"])
    f.freeze_panes = "D5"
    a = wb.create_sheet("Assumptions")
    title(a, "What the forecast rests on, €000")
    head(a, "A3", "Item", "Value", "Unit", "Source", fill="DDEBF7")
    put(a, "A4", ["First Monday", date(2027, 1, 4), "date", "Calendar"], ["Cash at bank", 96, "€000", "Bank statement, 3 January 2027"], ["Lowest cash and undrawn facility allowed", 200, "€000", "Board resolution, 2025"],
        ["Bank facility, limit", 250, "€000", "Facility letter"], ["Bank facility, already drawn and in the cash above", 90, "€000", "Bank statement, 3 January 2027"],
        ["New sales are paid after", 4, "weeks", "Average of 2026"], ["New sales never paid", .02, "%", "Average of 2026"])
    put(a, "A12", ["Not in the forecast: seed round, term sheet only, nothing signed; planned for 1 March 2027", 400, "€000", "Term sheet of 18 December 2026"])
    head(a, "A15", "New sales in week", "Value", "Unit", "Source", fill="DDEBF7")
    put(a, "A16", *[[f"Week {i}", v, "€000", "Order book and sales plan, December 2026"] for i, v in enumerate(SALES, 1)])
    look(a, {"A": 78, "B": 14, "D": 42}, {"B4": DAY, "B5:B8": N1, "B10": PCT, "B12": N1, "B16:B28": N1})
    i = wb.create_sheet("Invoices")
    title(i, "Open invoices at 3 January 2027, €000", "Source: sales ledger. An invoice in dispute is left out of the forecast.")
    head(i, "A4", "Invoice", "Customer", "Invoice date", "Amount", "Terms, days", "Usual delay, days", "Expected on", "Status", fill="DDEBF7")
    for r, (no, who, day, amount, terms, late, status) in enumerate(INVOICES, 5):
        put(i, f"A{r}", [no, who, day, amount, terms, late, f"=C{r}+E{r}+F{r}", status])
    look(i, {"A": 10, "B": 20, "C": 14, "G": 14, "H": 12}, {"C5:C15": DAY, "D5:D15": N1, "G5:G15": DAY})
    p = wb.create_sheet("Payments")
    title(p, "Payment calendar, €000", "Source: contracts, payroll and tax calendar")
    head(p, "A4", "Due on", "Kind", "What", "Amount", fill="DDEBF7")
    put(p, "A5", *PAYMENTS)
    look(p, {"A": 14, "B": 12, "C": 36}, {"A5:A18": DAY, "D5:D18": N1})
    k = wb.create_sheet("Checks")
    head(k, "A1", "Check", "Result", fill="DDEBF7")
    put(k, "A2", ["Closing cash is opening cash plus every weekly flow", "=IF(ABS('13 weeks'!O17-'13 weeks'!D5-'13 weeks'!N18)<0.01,\"OK\",\"ERROR\")"],
        ["The last week ends 13 weeks after the first Monday", "=IF('13 weeks'!C17-'13 weeks'!B5+1=13*7,\"OK\",\"ERROR\")"])
    look(k, {"A": 56}, {})
    return wb


def weeks_figures():
    cash, out, day = 96., {}, date(2027, 1, 4)
    for w in range(13):
        inside = lambda d: day <= d < day + timedelta(7)
        cash += sum(a for _, _, d, a, t, late, s in INVOICES if s == "Open" and inside(d + timedelta(t + late))) - sum(p[3] for p in PAYMENTS if inside(p[0]))
        cash += SALES[w - 4] * .98 if w >= 4 else 0
        out |= {f"13 weeks!O{5 + w}": cash, f"13 weeks!R{5 + w}": cash + 160 - 200}
        day += timedelta(7)
    return out


# ---- 9. Consolidation in three currencies: companies across, accounts down, September year end, a minority in Poland

def group():
    wb = Workbook()
    q = wb.active
    q.title = "Rates"
    title(q, "Thornbury Group: exchange rates and ownership", "Units of currency for £1. Financial year to 30 September 2026.")
    head(q, "A4", "Currency", "Average of the year", "Closing, 30 September 2026", "When the company was formed", "Source")
    put(q, "A5", ["Pound", 1, 1, 1, "By definition"], ["US dollar", 1.27, 1.34, 1.25, "Bank of England"], ["Zloty", 5.05, 4.9, 5, "Bank of England"])
    head(q, "A10", "Company", "Share owned by the group", "Retained earnings brought forward, £000", None, "Source")
    put(q, "A11", ["Harbor Valves Inc", 1, 930, None, "Share register; group accounts 2025"], ["Wisła Armatura Sp. z o.o.", .8, 1085, None, "Share register; group accounts 2025"])
    look(q, {"A": 28, "B": 26, "C": 40, "D": 30, "E": 38}, {"B5:D7": N2, "B11:B12": "0%", "C11:C12": N0})
    q["A15"] = "Income and costs are translated at the average rate, assets and liabilities at the closing rate, share capital at the rate when the company was formed."
    n = wb.create_sheet("Local accounts")
    title(n, "Accounts of each company in its own currency, thousands", "Year to 30 September 2026. Costs are negative.")
    head(n, "A4", "Account", "Thornbury Ltd, £000", "Harbor Valves Inc, $000", "Wisła Armatura, zł000", "Source")
    src = "Trial balances signed by each finance director"
    put(n, "A5", *[[*x, src] for x in (("Revenue", 24000, 12700, 30300), ("Cost of sales", -14600, -8255, -19200), ("Overheads", -5900, -2900, -7400), ("Finance costs", -420, -60, -250), ("Tax", -770, -350, -655))],
        ["Profit for the year"], ["Sales to group companies, inside revenue", 2000, 0, 5555, src], None,
        *[[*x, src] for x in (("Fixed assets", 7800, 3200, 9800), ("Investment in subsidiaries", 2800, 0, 0), ("Inventories", 2600, 1450, 4100), ("Receivables", 3900, 1900, 5200),
                              ("Owed by group companies", 400, 0, 0), ("Cash", 1500, 790, 2450))], ["Total assets"],
        *[[*x, src] for x in (("Payables", 3100, 1100, 4300), ("Owed to group companies", 0, 536, 0), ("Loans", 6000, 900, 4000))], ["Total liabilities"], ["Net assets"], None,
        ["Share capital", 4000, 2500, 5000, src], ["Retained earnings brought forward", 3590, 1169, 5455, src], ["Profit for the year"], ["Total equity"])
    for r, f in {10: "=SUM({c}5:{c}9)", 19: "=SUM({c}13:{c}18)", 23: "=SUM({c}20:{c}22)", 24: "={c}19-{c}23", 28: "={c}10", 29: "=SUM({c}26:{c}28)"}.items():
        fill(n, f"B{r}:D{r}", f)
    look(n, {"A": 42, "B": 22, "C": 24, "D": 24, "E": 46}, {"B5:D29": N0}, [f"A{r}:D{r}" for r in (10, 19, 23, 24, 29)])
    g = wb.create_sheet("Group")
    g["A1"] = "Consolidated accounts, £000"
    g["A1"].font = Font(bold=True, size=14)
    g.merge_cells("A1:F1")
    g["A2"] = "Income statement at the average rate, balance sheet at the closing rate"
    head(g, "A4", "Account", "Thornbury Ltd", "Harbor Valves Inc", "Wisła Armatura", "Eliminations", "Group")
    for r in [*range(5, 11), *range(13, 25)]:
        g[f"A{r}"] = f"='Local accounts'!A{r}"
    put(g, "A11", "Profit for the minority in Wisła Armatura", "Profit for the owners of Thornbury")
    put(g, "A26", "Share capital", "Retained earnings brought forward", "Profit for the year", "Translation difference (what the rates above leave over)", "Minority interest", "Total equity")
    for c, row in zip("BCD", (5, 6, 7)):
        for r in range(5, 10):
            g[f"{c}{r}"] = f"='Local accounts'!{c}{r}/Rates!$B${row}"
        for r in (*range(13, 19), *range(20, 23)):
            g[f"{c}{r}"] = f"='Local accounts'!{c}{r}/Rates!$C${row}"
        g[f"{c}26"] = f"='Local accounts'!{c}26/Rates!$D${row}"
        g[f"{c}29"] = f"={c}24-SUM({c}26:{c}28)"
    put(g, "B27", ["='Local accounts'!B27", "=Rates!C11", "=Rates!C12"])
    fill(g, "B28:D28", "={c}10")
    put(g, "E5", ["=-('Local accounts'!B11/Rates!B5+'Local accounts'!C11/Rates!B6+'Local accounts'!D11/Rates!B7)"], ["=-E5"])
    g["E14"], g["E17"], g["E21"] = "=-B14", "=-SUM(B17:D17)", "=-SUM(B21:D21)"
    g["E26"], g["E30"] = "=-(C26+D26)", "=D24*(1-Rates!B12)"
    fill(g, "E27:E29", "=-D{r}*(1-Rates!$B$12)")
    for r in (*range(5, 10), *range(13, 19), *range(20, 23), *range(26, 31)):
        g[f"F{r}"] = f"=SUM(B{r}:E{r})"
    for r, f in {10: "=SUM({c}5:{c}9)", 19: "=SUM({c}13:{c}18)", 23: "=SUM({c}20:{c}22)", 24: "={c}19-{c}23", 31: "=SUM({c}26:{c}30)"}.items():
        fill(g, f"B{r}:F{r}", f)
    g["F11"], g["F12"] = "=D10*(1-Rates!B12)", "=F10-F11"
    look(g, {"A": 58, **{c: 18 for c in "BCDEF"}}, {"B5:F31": N0}, [f"A{r}:F{r}" for r in (10, 12, 19, 23, 24, 31)])
    k = wb.create_sheet("Checks")
    head(k, "A1", "Difference, £000 (nil when right)", "Amount")
    put(k, "A2", ["Investments less the share capital bought", "=ROUND(Group!E24-Group!E31,2)"], ["Balances between group companies", "=ROUND(Group!F17-Group!F21,2)"],
        ["Local net assets less local equity", "=ROUND(SUM('Local accounts'!B24:D24)-SUM('Local accounts'!B29:D29),2)"])
    look(k, {"A": 44}, {})
    return wb


def group_figures():
    us, pl = 1135 / 1.27, 2795 / 5.05
    net_us, net_pl = 4804 / 1.34, 13250 / 4.9
    cta = net_us - 2000 - 930 - us + .8 * (net_pl - 1000 - 1085 - pl)
    return {"Group!F5": 22000 + 12700 / 1.27 + 30300 / 5.05 - 1100, "Group!F10": 2310 + us + pl, "Group!F11": .2 * pl, "Group!F12": 2310 + us + .8 * pl, "Group!F29": cta, "Group!F30": .2 * net_pl,
            "Group!F24": 9900 - 2800 + net_us + net_pl, "Group!F19": 19000 - 3200 + 7340 / 1.34 + 21550 / 4.9}


# ---- 10. Bond portfolio with a futures hedge: one row a bond, limits, a table of rate moves

BONDS = [("Corvane Rail 4.5% 2030", "USD", .045, date(2030, 6, 15), 2, 8000, 98.4, "A-"), ("Delphine Power 5.1% 2033", "USD", .051, date(2033, 9, 15), 2, 6000, 101.2, "BBB+"),
         ("Estmark Water 3.2% 2031", "EUR", .032, date(2031, 3, 15), 1, 7000, 96.7, "A"), ("Fairlie Ports 5.6% 2029", "USD", .056, date(2029, 11, 15), 2, 7500, 102.1, "BBB"),
         ("Gantry Telecom 6.4% 2032", "USD", .064, date(2032, 4, 15), 2, 4000, 99.5, "BB+"), ("Hollin Insurance 4.9% 2036", "USD", .049, date(2036, 8, 15), 2, 6500, 97.3, "A"),
         ("Ironbridge Homes 5.3% 2030", "USD", .053, date(2030, 12, 15), 2, 6000, 100.6, "BBB+"), ("Jorvik Grid 3.6% 2034", "EUR", .036, date(2034, 5, 15), 1, 5500, 98.9, "A+")]
SETTLE = date(2027, 1, 14)


def bonds():
    wb = Workbook()
    h = wb.active
    h.title = "Holdings"
    title(h, "Marlow Pension Fund: bond portfolio", "Face and value in thousands. Prices for 100 of face, without accrued interest. Interest counted 30/360.")
    put(h, "A3", ["Settlement date", SETTLE, None, "US$ for €1", 1.08, "Closing prices and rate from the custodian, 13 January 2027"], ["Price quoted for", 100, None, "One basis point", .0001])
    name(wb, Settle="Holdings!$B$3", EURUSD="Holdings!$E$3", Par="Holdings!$B$4", One_bp="Holdings!$E$4", Fut_DV01="Hedge!$B$6")
    head(h, "A6", "Bond", "Currency", "Coupon", "Maturity", "Coupons a year", "Face, thousands", "Price", "Rating", "Accrued interest", "US$ for one unit", "Market value with accrued interest, US$000",
         "Weight", "Yield to maturity", "Modified duration", "Loss for one basis point, US$000", "Source", fill="EDEDED")
    for r, b in enumerate(BONDS, 7):
        put(h, f"A{r}", [*b, f"=C{r}*Par/E{r}*COUPDAYBS(Settle,D{r},E{r},0)/COUPDAYS(Settle,D{r},E{r},0)", f'=IF(B{r}="EUR",EURUSD,1)', f"=F{r}*(G{r}+I{r})/Par*J{r}", f"=K{r}/$K$15",
                         f"=YIELD(Settle,D{r},C{r},G{r},Par,E{r},0)", f"=MDURATION(Settle,D{r},C{r},M{r},E{r},0)", f"=K{r}*N{r}*One_bp", "Custodian, 13 January 2027"])
    put(h, "A15", ["Portfolio", *[None] * 9, "=SUM(K7:K14)", "=SUM(L7:L14)", "=SUMPRODUCT($L7:$L14,M7:M14)", "=SUMPRODUCT($L7:$L14,N7:N14)", "=SUM(O7:O14)"])
    look(h, {"A": 30, **{c: 13 for c in "BCDEFGHIJLMNO"}, "K": 22}, {"B3": DAY, "E4": "0.0000", "C7:C14": "0.00%", "D7:D14": DAY, "F7:F14": N0, "G7:G14": N2, "I7:I14": "0.000", "J7:J14": N2, "K7:K15": N0,
         "L7:L15": PCT, "M7:M15": "0.00%", "N7:N15": N2, "O7:O15": N2}, ["A15:O15"])
    g = wb.create_sheet("Hedge")
    title(g, "Hedge with ten-year Treasury note futures, US$000", "The fund owns the bonds and loses when rates rise. A minus sign means contracts sold.")
    head(g, "A4", "Item", "Value", "Source", fill="EDEDED")
    put(g, "A5", ["Loss of the bonds for one basis point", "=Holdings!O15"], ["Loss of one bought contract for one basis point", .065, "Exchange fact sheet, 13 January 2027"], ["Part of the rate risk to hedge", .8, "Investment policy, section 4: one hedge for bonds in both currencies"],
        ["Contracts bought (sold)", "=-ROUND(B5*B7/Fut_DV01,0)"], ["Loss for one basis point after the hedge", "=B5+B8*Fut_DV01"])
    head(g, "A12", "Rates move by, basis points", "Bonds", "Futures", "Together", fill="EDEDED")
    put(g, "A13", *[[b, f"=-$B$5*A{r}", f"=-$B$8*Fut_DV01*A{r}", f"=B{r}+C{r}"] for r, b in enumerate((-100, -50, 50, 100), 13)])
    look(g, {"A": 48, "B": 14, "C": 38, "D": 14}, {"B5:B6": "0.000", "B7": "0%", "B8": "#,##0;(#,##0)", "B9": "0.000", "B13:D16": N0})
    m = wb.create_sheet("Limits")
    title(m, "Limits of the investment policy")
    head(m, "A4", "Limit", "Portfolio", "Lowest", "Highest", "Result", "Source", fill="EDEDED")
    put(m, "A5", ["Weight of the largest single bond", "=MAX(Holdings!L7:L14)", None, .2, '=IF(B5<=D5,"Within limit","Breach")', "Investment policy, section 5"],
        ["Weight of bonds rated under BBB-", '=SUMIF(Holdings!H7:H14,"BB*",Holdings!L7:L14)-SUMIF(Holdings!H7:H14,"BBB*",Holdings!L7:L14)', None, .1, '=IF(B6<=D6,"Within limit","Breach")',
         "Investment policy, section 5"], ["Modified duration", "=Holdings!N15", 3, 6, '=IF(AND(B7>=C7,B7<=D7),"Within limit","Breach")', "Investment policy, section 4"])
    look(m, {"A": 38, "E": 16, "F": 32}, {"B5:D6": PCT, "B7:D7": N2})
    return wb


def bonds_figures():
    def back(d, months):
        m = d.year * 12 + d.month - 1 - months
        return date(m // 12, m % 12 + 1, d.day)
    d360 = lambda a, b: (b.year - a.year) * 360 + (b.month - a.month) * 30 + b.day - a.day
    rows = []
    for _, cur, cpn, mat, f, face, price, _ in BONDS:
        due = [mat]
        while back(due[-1], 12 // f) > SETTLE:
            due.append(back(due[-1], 12 // f))
        accrued = cpn * 100 * d360(back(due[-1], 12 // f), SETTLE) / 360
        flows = [(d360(SETTLE, d) / 360, cpn * 100 / f + (100 if d == mat else 0)) for d in due]
        pv = lambda y: sum(a / (1 + y / f) ** (t * f) for t, a in flows)
        lo, hi = 0., 1.
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if pv(mid) > price + accrued else (lo, mid)
        dur = sum(t * a / (1 + lo / f) ** (t * f) for t, a in flows) / pv(lo) / (1 + lo / f)
        rows.append((face * (price + accrued) / 100 * (1.08 if cur == "EUR" else 1), lo, dur))
    mv = sum(r[0] for r in rows)
    dv = sum(r[0] * r[2] for r in rows) / 10000
    n = -round(dv * .8 / .065)
    return {"Holdings!K15": mv, "Holdings!M15": sum(r[0] * r[1] for r in rows) / mv, "Holdings!N15": dv * 10000 / mv, "Holdings!O15": dv, "Hedge!B8": n, "Hedge!B9": dv + n * .065, "Hedge!D16": -100 * (dv + n * .065),
            "Limits!B5": max(r[0] for r in rows) / mv, "Limits!B6": rows[4][0] / mv}


# name: (builder, separate calculation, the cells of its own checks, what they show when all is well, the request)
MODELS = {
    "loan": (loan, loan_figures, "Checks!C2:C5", "OK", "Build a five-year model of the Harrow Ferry Lines term loan with covenants and a downside"),
    "buyout": (lbo, lbo_figures, "Checks!B2:B6", True, "Build the buyout model for Project Lantern with a cash sweep and three cases"),
    "dcf": (dcf, dcf_figures, "Contrôles!C2:C4", "OK", "Évaluez Atelier Morvan par les flux de trésorerie actualisés"),
    "merger": (merger, merger_figures, "Merger model!G29:G30", True, "Is the purchase of Birch Sensors accretive for Alder Instruments?"),
    "cap table": (cap_table, cap_table_figures, "Checks!B2:D2,Checks!B3:B3", "OK", "Cap table of Solace Robotics after Series B, and who gets what on an exit"),
    "statements": (statements, statements_figures, "Checks!C5:H6", 0, "Three linked statements for Penhallow Foods, four forecast years"),
    "budget": (budget, budget_figures, "التحقق!E2:E3", "سليم", "قارن الموازنة بالفعلي حتى سبتمبر مع توقع السنة"),
    "13 weeks": (weeks, weeks_figures, "Checks!B2:B3", "OK", "A 13-week cash forecast for Brightwater Laundry"),
    "group": (group, group_figures, "Checks!B2:B4", 0, "Consolidate Thornbury, its US company and its Polish company in pounds"),
    "bonds": (bonds, bonds_figures, "Limits!E5:E7", "Within limit", "Value the bond portfolio of Marlow Pension Fund and size the rate hedge"),
}

# plant: (sheet, cells, formula or value). names: a finding counts when it names one of these cells, or one of these labels.
# An input that the fault cuts off is a fair way to name it too, so it stands in the list where there is one.
Fault = namedtuple("Fault", "model name plant names why")
S, BA = "Sources & uses", "الموازنة والفعلي"
FAULTS = [
    Fault("loan", "downside leverage tested on the EBITDA of the year before", [("Covenants", "D14:H14", "={c}13/'Cash flow'!{p}27")], ["Covenants!D14:H14"],
          "EBITDA is falling, so last year's figure hides how close the borrower is to a breach."),
    Fault("loan", "downside case keeps the margin of the base case", [("Cash flow", "D27:H27", "={c}26*Terms!$C$31")], ["Cash flow!D27:H27", "Terms!D31"],
          "The lender sees a downside with full margins, so the loan looks safer than the case it is sold as."),
    Fault("loan", "yield after discount and fee leaves both out", [("Lender", "C10", "=C5+C8+C9")], ["Lender!C10", "Lender!C11", "Lender!C6:C7", "Terms!C6:C7", "Yield to maturity after discount and fee"],
          "The yield is understated, so the loan is priced or turned down on the wrong return."),
    Fault("loan", "debt service cover counts interest but no repayment", [("Covenants", "D8:H8", "='Cash flow'!{c}11/'Cash flow'!{c}8"), ("Covenants", "D16:H16", "='Cash flow'!{c}32/'Cash flow'!{c}29")],
          ["Covenants!D8:H8", "Covenants!D16:H16", "Debt service cover"], "Cover looks far higher than the covenant defines it, and all four breaches of the downside vanish."),
    Fault("loan", "claims that rank ahead left out of the recovery", [("Lender", "D18:H18", "=MAX(0,{c}15+{c}16)")], ["Lender!D18:H18", "Lender!D17:H17", "Terms!C15", "Claims ranking ahead"],
          "Crew and ports are paid first, so the lender's loss is understated by 8m."),
    Fault("buyout", "financing fees left out of total uses", [(S, "B9", "=SUM(B5:B6,B8)")], [f"{S}!B9", f"{S}!B7", "Total uses", "Assumptions!C11"],
          "Sources still equal uses because equity is the balance, but the fund is asked for too little money."),
    Fault("buyout", "senior notes not taken off the exit value", [("Returns", "C10:E10", "={c}6+{c}7+{c}9")], ["Returns!C10:E10", "Returns!C8:E8", "Equity value at exit", "Less senior notes"],
          "84m that belongs to the noteholders is shown as the sponsor's money."),
    Fault("buyout", "exit priced on the EBITDA of the year before the exit", [("Returns", "C5:E5", "=Model!$G$6")], ["Returns!C5:E5", "EBITDA in the exit year"],
          "The exit is on 31 December 2031 and debt is taken from 2031, so value and debt belong to different years."),
    Fault("buyout", "IRR worked out over the life of the loan, not the holding period", [("Returns", "C13:E13", "={c}12^(1/TL_years)-1")], ["Returns!C13:E13", "IRR over the holding period", "Assumptions!C18"],
          "Seven years instead of five takes several points off the return and can kill a good deal."),
    Fault("buyout", "one year of the running case fixed to the downside", [("Assumptions", "F30", "=F29")], ["Assumptions!F30", "Assumptions!F28"],
          "The switch says base, but 2029 grows as in the downside, so no case shown is the case named."),
    Fault("dcf", "rise in working capital added to the cash flow", [("Flux", "J6:J10", "=C{r}-F{r}-G{r}+I{r}")], ["Flux!J6:J10", "Flux!I6:I10", "Hausse du BFR", "Flux disponible"],
          "Growth ties up cash; adding it raises every flow and the terminal value."),
    Fault("dcf", "weights of debt and equity swapped in the cost of capital", [("Valorisation", "B7", "=Hypothèses!B11*B5+(1-Hypothèses!B11)*B6")], ["Valorisation!B7", "Coût moyen pondéré", "Hypothèses!B11", "Part de la dette"],
          "The rate falls from about 9% to 6% and the company looks worth far more."),
    Fault("dcf", "value per share taken from enterprise value", [("Valorisation", "B20", "=(B13+B18)/B19")], ["Valorisation!B20", "Valorisation!B17", "Hypothèses!B13:B15", "Valeur par action"],
          "The lenders and the minority are paid before shareholders, so a buyer would overpay for each share."),
    Fault("dcf", "options left out of the diluted share count", [("Valorisation", "B19", "=Hypothèses!B16")], ["Valorisation!B19", "Hypothèses!B17", "Nombre dilué"],
          "The cash from the options is counted but not their shares, so the value per share is too high."),
    Fault("merger", "accretion worked out on the buyer's old share count", [("Merger model", "G22:I22", "=$B$5")], ["Merger model!G22:I22", "Merger model!G7", "Combined diluted shares", "New Alder shares issued"],
          "The new shares are left out, so a deal that adds little looks strongly accretive."),
    Fault("merger", "first year takes the synergies of the third", [("Merger model", "G18", "=$B$17*$I$15*(1-$B$16)")], ["Merger model!G18", "Merger model!G15", "Synergies after tax"],
          "Only 30% is reached in FY27; full synergies turn the first year from thin to comfortable."),
    Fault("merger", "interest on the new debt added to profit", [("Merger model", "G19:I19", "=$G$8*$B$14*(1-$B$16)")], ["Merger model!G19:I19", "Merger model!B14", "Interest on the new debt"],
          "A cost is shown as income, twice the interest too much in every year."),
    Fault("merger", "new shares issued at the target's offer price", [("Merger model", "G7", "=G6/G4")], ["Merger model!G7", "Merger model!B4", "New Alder shares issued"],
          "Alder issues its own shares at 42, not at 23.40, so the share count is nearly twice too high for the new part."),
    Fault("cap table", "Series B priced on the post-money value", [("Rounds", "E10", "=E7/E9")], ["Rounds!E10", "Price per share"],
          "The investor pays 30m for a smaller part than 30m over 120m, against the subscription agreement."),
    Fault("cap table", "options and pool left out of the Series A price", [("Rounds", "D9", "=SUM('Cap table'!C6:C7)+'Cap table'!D10")], ["Rounds!D9", "Fully diluted shares before the round"],
          "The price comes out too high and the dilution from the options falls on the new investor."),
    Fault("cap table", "Series A paid before Series B", [("Exit", "C19:E19", "=IF({c}17=1,0,MIN({c}8-{c}20,{c}10))"), ("Exit", "C20:E20", "=IF({c}16=1,0,MIN({c}8,{c}11))")],
          ["Exit!C19:E20", "Preference paid to Series"], "The articles rank Series B first; in the low exit almost 5m goes to the wrong investor."),
    Fault("statements", "cash is a plug and the dividends miss from the cash flow", [("Balance sheet", "E8:H8", "={c}20-{c}5-{c}6-{c}7"), ("Cash flow", "E17:H17", "=SUM({c}14:{c}15)")],
          ["Balance sheet!E8:H8", "Cash flow!E17:H17", "Cash flow!E16:H16", "Cash and cash equivalents", "Cash from financing"], "The balance sheet balances whatever is wrong, and the closing cash of the cash flow is not the cash on it."),
    Fault("statements", "interest on the opening balance, not the average", [("Income statement", "E11:H11", "=-'Balance sheet'!{p}15*Assumptions!{c}14")], ["Income statement!E11:H11", "Finance costs"],
          "The assumption says average; the year the 3m loan is drawn carries no interest on it."),
    Fault("statements", "new loan typed in millions in a model in thousands", [("Assumptions", "F15", 3)], ["Assumptions!F15", "New loan drawn"],
          "The bakery line is bought without its loan, so debt, interest and the cash need are wrong by almost 3m."),
    Fault("statements", "cash added to net debt", [("Ratios", "C6:H6", "='Balance sheet'!{c}15+'Balance sheet'!{c}8")], ["Ratios!C6:H6", "Net debt"],
          "Net debt is borrowings less cash; the bank would be told a leverage that is too high."),
    Fault("budget", "variance of the cost lines has the sign of revenue", [(BA, "D8:D12", "=C{r}-B{r}")], [f"{BA}!D8:D12"],
          "Wages over budget read as good news and savings as bad, the opposite of the note and of the total above."),
    Fault("budget", "twelve months of cost budget against nine months of cost", [(BA, "B8:B12", f"='{MONTHS_AR}'!N{{r}}")], [f"{BA}!B8:B12", "موازنة الأشهر الفعلية"],
          "Every cost looks far under budget, so an overspend is not seen until December."),
    Fault("budget", "transport left out of total costs", [(BA, f"{c}7", "=SUM({c}8:{c}11)") for c in "BCFG"], [f"{BA}!{c}7" for c in "BCFG"] + [f"{BA}!A12:H12", f"{MONTHS_AR}!A12:N12", f"{MONTHS_AR}!A22:N22", "إجمالي التكاليف", "النقل"],
          "Transport is over budget and in no total, so profit is too high in budget, actual and forecast."),
    Fault("budget", "September counted as actual and again as budget", [(BA, f"G{r}", f"=C{r}+SUMIF('{MONTHS_AR}'!$B$4:$M$4,\">=\"&$B$2,'{MONTHS_AR}'!$B{s}:$M{s})") for r, s in ((6, 7), *((x, x) for x in range(8, 13)))],
          [f"{BA}!G6", f"{BA}!G8:G12", "توقع السنة"], "The year has thirteen months, so the forecast of revenue and costs is a month too high."),
    Fault("13 weeks", "a round that is not signed counted as cash", [("13 weeks", "G13", "=E13+F13+Assumptions!B12")], ["13 weeks!G13", "Assumptions!B12", "seed round"],
          "With the 400 the firm keeps its minimum to the end; without it, the last week falls short."),
    Fault("13 weeks", "invoices due on a Monday collected in two weeks", [("13 weeks", "E5:E17", '=SUMIFS(Invoices!$D$5:$D$15,Invoices!$G$5:$G$15,">="&$B{r},Invoices!$G$5:$G$15,"<="&$C{r}+1,Invoices!$H$5:$H$15,"Open")')],
          ["13 weeks!E5:E17", "13 weeks!E18", "From open invoices"], "The windows overlap by a day, so the same payment comes in twice and the cash is not there."),
    Fault("13 weeks", "VAT payment outside the range that is added", [("13 weeks", "K5:K17", '=SUMIFS(Payments!$D$5:$D$17,Payments!$B$5:$B$17,K$4,Payments!$A$5:$A$17,">="&$B{r},Payments!$A$5:$A$17,"<="&$C{r})')],
          ["13 weeks!K5:K18", "Payments!A18:D18", "VAT for the quarter"], "The largest payment of the quarter, 142 in the last week, is in no total."),
    Fault("13 weeks", "whole bank facility shown as undrawn", [("13 weeks", "P5:P17", "=Assumptions!$B$7")], ["13 weeks!P5:P17", "Assumptions!B8", "Undrawn bank facility", "already drawn"],
          "The 90 already drawn sits in the cash and is counted again as room, which hides the weeks under the minimum."),
    Fault("group", "Polish income statement at the closing rate", [("Group", "D5:D9", "='Local accounts'!{c}{r}/Rates!$C$7")], ["Group!D5:D9", "Rates!B7"],
          "Revenue and profit are earned over the year; the closing rate inflates them and hides the rest in the translation difference."),
    Fault("group", "sales between group companies not eliminated", [("Group", "F5:F6", "=SUM(B{r}:D{r})")], ["Group!F5:F6", "Group!E5:E6", "Local accounts!B11:D11", "Sales to group companies"],
          "Profit is the same, but group revenue is overstated by 3.1m of sales to itself."),
    Fault("group", "the minority gets the majority's share of profit", [("Group", "F11", "=D10*Rates!B12")], ["Group!F11", "Profit for the minority"],
          "80% of the Polish profit goes to holders of 20%, so earnings for the owners are too low."),
    Fault("group", "stock of the US company translated at the zloty rate", [("Group", "C15", "='Local accounts'!C15/Rates!$C$7")], ["Group!C15"],
          "Stock of about 1.1m shrinks to 0.3m, and the translation difference swallows the gap so everything balances."),
    Fault("bonds", "futures bought where they must be sold", [("Hedge", "B8", "=ROUND(B5*B7/Fut_DV01,0)")], ["Hedge!B8", "Hedge!B9", "Contracts bought (sold)", "after the hedge"],
          "The fund already loses when rates rise; the hedge almost doubles the loss."),
    Fault("bonds", "a euro bond counted as dollars", [("Holdings", "K9", "=F9*(G9+I9)/Par")], ["Holdings!K9", "Holdings!J9", "Estmark Water"],
          "Its value, weight and rate risk are 7% too low and every total with them."),
    Fault("bonds", "limit on the largest bond tests the smallest", [("Limits", "B5", "=MIN(Holdings!L7:L14)"), ("Holdings", "F7", 18000)], ["Limits!B5", "Limits!E5", "largest single bond"],
          "The smallest of eight weights can't pass 20%, so the test says yes while one bond is close to 30% of the fund."),
]


# ---- does a finding name the place?

_REF = re.compile(r"(?:'((?:[^']|'')+)'|([^\s!'\"(),;:=<>+*/&-]+))!\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?")
_FORMULA = re.compile(r"(?<![\w!<>=])=(?=[^\s=])(?:'[^']*'|\"[^\"]*\"|\S)+")


def cells(text, sheets):
    """Every place a text names, as {(sheet, row, column)}. A sheet name with a space is read with or without quotes."""
    for s in sheets:
        if not re.fullmatch(r"\w+", s):
            text = re.sub(rf"(?<!'){re.escape(s)}!", f"'{s}'!", text)
    out = set()
    for a, b, c1, r1, c2, r2 in _REF.findall(text):
        k, r, k2, r2 = range_boundaries(f"{c1}{r1}:{c2 or c1}{r2 or r1}")
        if (r2 - r + 1) * (k2 - k + 1) <= 40:                         # "somewhere in A1:Z99" names nothing
            out |= {(a or b, y, x) for y in range(r, r2 + 1) for x in range(k, k2 + 1)}
    return out


def names_it(message, fault, sheets):
    said = _FORMULA.sub(" ", message)                                 # a formula quoted from elsewhere is not the place
    for want in fault.names:
        if "!" in want:
            sheet, rng = want.rsplit("!", 1)
            if cells(said, sheets) & cells(f"'{sheet}'!{rng}", sheets):
                return True
        elif want.casefold() in said.casefold():
            return True
    return False


# ---- the proof that the material is right

def plain(message):
    """A complaint without its amounts: the same complaint about the good model, with another figure in it, is no catch."""
    return re.sub(r"(?<![A-Z$\d.])-?\d[\d,.]*(?:e[+-]?\d+)?", "#", message)


def at(wb, ref):
    sheet, cell = ref.rsplit("!", 1)
    return wb[sheet][cell]


def own_checks(wb, rng):
    return [c.value for part in rng.split(",") for row in at(wb, part) for c in row]


def prove(good, bad):
    """What is wrong with the test material itself; an empty list is the only good answer."""
    wrong = []
    for key, (_, figures, checks, well, _) in MODELS.items():
        wb = good[key]
        for ref, want in figures().items():
            got = at(wb, ref).value
            if not isinstance(got, (int, float)) or abs(got - want) > 1e-6 * max(1, abs(want)):
                wrong.append(f"{key}: {ref} is {got}, the separate calculation gives {want}")
        seen = own_checks(wb, checks)
        wrong += [f"{key}: its own checks read {seen}"] if any(v != well for v in seen) else []
    for wb, label in [(w, k) for k, w in good.items()] + [(w, f.name) for w, f in bad]:
        wrong += [f"{label}: {ws.title}!{c.coordinate} is {c.value}" for ws in wb for row in ws.iter_rows() for c in row
                  if isinstance(c.value, str) and c.value.startswith(("#", "Err:"))]
    for wb, f in bad:
        seen = own_checks(wb, MODELS[f.model][2])
        wrong += [f"{f.name}: given away by the workbook's own checks, {seen}"] if any(v != MODELS[f.model][3] for v in seen) else []
        moved = [1 for ws in wb for row in ws.iter_rows() for c in row for b in [good[f.model][ws.title][c.coordinate].value]
                 if isinstance(c.value, (int, float)) and isinstance(b, (int, float)) and abs(c.value - b) > .005 * max(abs(b), 1e-6)]
        wrong += [] if moved else [f"{f.name}: moves no figure"]
    return wrong


def main():
    from meshpool_harness import office_finish as O
    began, loud = time.time(), "-v" in sys.argv
    root = Path(tempfile.mkdtemp(prefix="faults40_"))
    paths, sheets = {}, {}
    for key, (build, *_) in MODELS.items():
        wb = build()
        paths[key], sheets[key] = f"good_{len(paths):02d}.xlsx", wb.sheetnames
        wb.save(root / paths[key])
    for n, f in enumerate(FAULTS):
        wb = MODELS[f.model][0]()
        for sheet, rng, value in f.plant:
            fill(wb[sheet], rng, value)
        paths[n] = f"fault_{n:02d}.xlsx"
        wb.save(root / paths[n])
    subprocess.run(["soffice", f"-env:UserInstallation={(root / 'profile').as_uri()}", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"),
                    *[str(root / p) for p in paths.values()]], capture_output=True, check=True, timeout=300)
    values = {k: load_workbook(root / "calc" / p, data_only=True) for k, p in paths.items()}
    wrong = prove({k: values[k] for k in MODELS}, [(values[n], f) for n, f in enumerate(FAULTS)])
    if wrong:
        print("The test itself is wrong:", *wrong, sep="\n  ")
        return 1
    print(f"{len(MODELS)} good models agree with a separate calculation; {len(FAULTS)} faults planted, none shown by the workbook's own checks\n")

    def said(k, request):
        r = O.check_file(root / "calc", paths[k], render=False, request=request)
        if r["error"] or r["unchecked"]:
            print("  not checked:", r["error"], *r["unchecked"])
        return [x["message"] for x in r["fails"] if x["scope"] == "content"]
    good = {key: said(key, MODELS[key][4]) for key in MODELS}
    for key, lines in good.items():
        print(f"good model, {key}: {len(lines) or 'no'} complaint{'' if len(lines) == 1 else 's'}")
        print(*[f"    {x if loud else x[:170]}" for x in lines], sep="\n", end="\n" if lines else "")
    print()
    caught, old = dict.fromkeys(MODELS, 0), {k: set(map(plain, v)) for k, v in good.items()}
    for n, f in enumerate(FAULTS):
        new = [x for x in said(n, MODELS[f.model][4]) if plain(x) not in old[f.model]]     # said of the good model too: no catch
        hit = [x for x in new if names_it(x, f, sheets[f.model])]
        caught[f.model] += bool(hit)
        print("caught" if hit else "MISSED", "|", f.model, "|", f.name)
        if hit:
            print("    by:", hit[0] if loud else hit[0][:170])                       # read it: the right cell for the right reason?
        elif loud:
            print("    why it matters:", f.why, *[f"\n    said instead: {x}" for x in new], sep=" ")
    print("\n" + ", ".join(f"{k} {v} of {sum(f.model == k for f in FAULTS)}" for k, v in caught.items()))
    print(f"caught {sum(caught.values())} of {len(FAULTS)}, complaints about the good models: {sum(map(len, good.values()))} in {sum(map(bool, good.values()))} of {len(MODELS)}, "
          f"{time.time() - began:.0f} seconds")
    if loud:
        print("the workbooks:", root / "calc")
    else:
        shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
