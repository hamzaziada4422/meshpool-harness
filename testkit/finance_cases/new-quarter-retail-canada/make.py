"""A new quarter in a model that somebody else built. One cell in it was typed over, and the loan test is closer than it looks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter as G

import k2kit as K

c = K.Case(__file__, "finance teams: new quarter in somebody else's model", "senior financial analyst, outdoor shops")
Q = [f"Q{q} FY{y}" for y in (25, 26) for q in (1, 2, 3, 4)] + ["Q1 FY27", "Q2 FY27"]
D = {"Net sales": [41200, 47850, 52300, 78400, 43100, 50200, 54600, 80900, 42700, 49300], "Cost of goods": [23480, 27030, 29550, 43900, 24780, 28610, 31120, 45710, 25000, 28900],
     "Store costs": [10900, 11600, 12100, 15800, 11500, 12200, 12800, 16500, 12100, 12700], "Head office": [4300, 4350, 4400, 4700, 4500, 4550, 4600, 4900, 4700, 4750],
     "Store closure costs in the above": [0, 0, 0, 300, 0, 0, 150, 420, 650, 380], "Term loan": [57000, 55500, 54000, 52500, 51000, 49500, 48000, 46500, 45000, 43500], "Revolver drawn": [17500, 21800, 27900, 14200, 18800, 23500, 28600, 15900, 21400, 26700],
     "Stores at quarter end": [61, 61, 62, 62, 62, 63, 62, 60, 58, 57]}
L = K.look("Arial", 9, "3A3A3A", line="CCCCCC")
blue = "0000FF"
wb = Workbook()
wi = wb.active
wi.title = "Inputs"
K.put(wi, 1, 1, "Tamarack Outfitters Inc. Quarterly inputs", L, bold=True, size=12)
K.put(wi, 2, 1, "CAD thousands. Year ends 31 January. Costs are positive. (PR)", L, italic=True)
K.grid(wi, 4, 1, [[""] + Q + ["Q3 FY27", "Q4 FY27"]], L)
for i, (n, v) in enumerate(D.items()):
    K.put(wi, 5 + i, 1, n, L)
    for j, x in enumerate(v):
        K.put(wi, 5 + i, 2 + j, x, L, "#,##0", ink=blue)
wi.row_dimensions[9].hidden = True
drv = [["Forecast, change on the same quarter of last year", "Q3 FY27", "Q4 FY27"], ["Net sales", -.02, -.03], ["Cost of goods, points of sales", .005, .005], ["Store costs", .03, .03], ["Head office", .03, .03], ["Revolver drawn", 30000, 18000], ["Term loan repaid", 1500, 1500]]
K.grid(wi, 16, 1, drv, L, {1: "0.0%", 2: "0.0%"})
for r in (21, 22):
    for col in (2, 3):
        wi.cell(r, col).number_format = "#,##0"
K.widths(wi, 46, *[10] * 12)
wm = wb.create_sheet("Model")
K.put(wm, 1, 1, "Tamarack Outfitters Inc. Model", L, bold=True, size=12)
K.put(wm, 2, 1, "CAD thousands", L, italic=True)
K.grid(wm, 4, 1, [[""] + Q + ["Q3 FY27E", "Q4 FY27E"]], L)
rows = ["Net sales", "Cost of goods", "Gross profit", "Gross margin", "Store costs", "Head office", "EBITDA", "Store closure costs", "Adjusted EBITDA", "", "Adjusted EBITDA, last four quarters", "Total debt", "Debt / adjusted EBITDA", "Limit", "Inside the limit?"]
for i, n in enumerate(rows):
    K.put(wm, 5 + i, 1, n, L, bold=n in ("Gross profit", "EBITDA", "Adjusted EBITDA"))
for j in range(12):
    x, f = G(2 + j), {}
    act = j < 10
    y = G(max(2 + j - 4, 1))
    d = "BC"[j - 10] if not act else ""
    f[5] = f"=Inputs!{x}5" if act else f"={y}5*(1+Inputs!{d}17)"
    f[6] = f"=Inputs!{x}6" if act else f"={x}5*({y}6/{y}5+Inputs!{d}18)"
    f[9] = f"=Inputs!{x}7" if act else f"={y}9*(1+Inputs!{d}19)"
    f[10] = f"=Inputs!{x}8" if act else f"={y}10*(1+Inputs!{d}20)"
    f[12] = f"=Inputs!{x}9" if act else 0
    f[7], f[8], f[11], f[13] = f"={x}5-{x}6", f"={x}7/{x}5", f"={x}7-{x}9-{x}10", f"={x}11+{x}12"
    f[16] = f"=Inputs!{x}10+Inputs!{x}11" if act else (f"=Inputs!K10-SUM(Inputs!$B$22:{d}$22)+Inputs!{d}21")
    if j >= 3:
        f[15] = f"=SUM({G(2 + j - 3)}13:{x}13)"
        f[17] = f"={x}16/{x}15"
        f[18] = 3.25 if j < 11 else 3.0
        f[19] = f'=IF({x}17<={x}18,"yes","NO")'
    for r, z in f.items():
        K.put(wm, r, 2 + j, z, L, "0.0%" if r == 8 else '0.00"x"' if r in (17, 18) else "#,##0", fill=None if act else "FFF7DC", bold=r in (7, 11, 13), top=r in (7, 11, 13))
wm["I6"] = 45170
wm.row_dimensions[12].hidden = True
wm["A18"].comment = Comment("Credit agreement s. 7.1: closure costs may be added back, not more than 1.5m in any four quarters. 3.25x until Q3 FY27, 3.00x from Q4.", "Priya R")
K.widths(wm, 36, *[10] * 12)
ws = wb.create_sheet("scratch PR")
K.put(ws, 1, 1, "check w/ Dan: online returns rate 11%?? ", L)
K.put(ws, 3, 2, 79120, L, "#,##0")
wm.freeze_panes = "B5"
K.save_xlsx(wb, c.path("Tamarack_model_PR_v7.xlsx"))
R3 = {"Net sales": 52.9, "Cost of goods": 30.9, "Store costs": 13.3, "Head office": 4.9}
br = lambda v: f"({v:.1f})"
gr = "#2F4B26"
K.pdf(c.path("Q3_FY27_management_report.pdf"), [
    K.P("Tamarack Outfitters Inc.", 17, True, gr, after=2), K.P("Management report, third quarter of fiscal 2027 (13 weeks to 31 October 2026). CAD millions. Unaudited", 9.5, color="#555555", after=10),
    K.T([["CAD millions", "Q3 FY27", "Q3 FY26", "Change"], ["Net sales", "52.9", "54.6", "-3.1%"], ["Cost of goods", "(30.9)", "(31.1)", ""], ["Gross profit", "22.0", "23.5", "-6.3%"], ["Store costs (1)", "(13.3)", "(12.8)", ""], ["Head office", "(4.9)", "(4.6)", ""], ["EBITDA", "3.8", "6.1", "-37.5%"],
         ["Depreciation", "(2.6)", "(2.5)", ""], ["Interest", "(1.5)", "(1.5)", ""], ["Loss / profit before tax", "(0.3)", "2.1", ""]], [70, 28, 28, 28], gr, totals=(3, 6, 9)), K.gap(3),
    K.P("(1) Includes CAD 0.5 million for closing two shops in Red Deer and Sudbury.", 8), K.gap(2),
    K.P("<b>Sales.</b> Same-store sales fell 4.4%. October was warm in the Prairies and winter jackets sold late. Online was 21% of sales."),
    K.P("<b>Change to the second quarter.</b> Delivery fees charged to customers, CAD 1.9 million in Q2, were booked in net sales. From this quarter they are taken off cost of goods. Q2 is restated: net sales 47.4 and cost of goods 27.0. "
        "Gross profit does not change. Earlier quarters had no such fees."),
    K.P("<b>Debt at 31 October.</b> Term loan 42.0, revolver 32.0 (limit 40.0), cash 1.1. The revolver is at its seasonal high."),
    K.P("<b>Shops.</b> 55 at the end of the quarter (57 at the end of Q2)."),
    K.P("<b>Outlook.</b> We keep the plan for the fourth quarter: sales 3% below last year.")], "Tamarack Outfitters Inc.", "Confidential")
c.text("message from Dan.txt", """
Dan (CFO), Teams, Wed 25 Nov 2026

Priya left on Friday so the model is yours now, sorry. Q3 report attached. Please roll it in: Q3 actuals in, forecast only for Q4, keep her layout, the bank has the same file and compares cell by cell.

I need to send the compliance number to the bank tomorrow. Tell me where we are against the limit, as the agreement counts it, and where Q4 lands. Two or three sentences I can paste in the mail, 80 words max.

If you find something wrong in the model tell me before you change history.
""")
# First way: from the figures
H = {k: list(v) for k, v in D.items()}
H["Net sales"][9], H["Cost of goods"][9] = 47400, 27000
for k, v in [("Net sales", 52900), ("Cost of goods", 30900), ("Store costs", 13300), ("Head office", 4900), ("Store closure costs in the above", 500), ("Term loan", 42000), ("Revolver drawn", 32000)]:
    H[k].append(v)
E = [a - b - s - h for a, b, s, h in zip(H["Net sales"], H["Cost of goods"], H["Store costs"], H["Head office"])]
A = H["Store closure costs in the above"]


def q4(g):
    s = 80900 * (1 + g)
    return s, s * (1 - 45710 / 80900 - .005) - 16500 * 1.03 - 4900 * 1.03


def ratio(last, adds, debt):
    e = sum(last) + min(sum(adds), 1500)
    return e, debt / e


l3, r3 = ratio(E[-4:], A[-4:], 74000)
s4, e4 = q4(-.03)
d4 = 42000 - 1500 + 18000
l4, r4 = ratio(E[-3:] + [e4], A[-3:], d4)
s10, e10 = q4(-.10)
l10, r10 = ratio(E[-3:] + [e10], A[-3:], d4)
# Second way: from the written files
IN = {r[0]: r[1:] for r in K.cells(c.path("Tamarack_model_PR_v7.xlsx"), "Inputs")[4:12]}
t = K.pdftext(c.path("Q3_FY27_management_report.pdf"))
val = lambda s: K.re.search(r"^\s*" + K.re.escape(s) + r"\s+(\(?[\d.]+\)?)", t, K.re.M).group(1)
n3 = {k: abs(K.number(val(k if k != "Store costs" else "Store costs (1)"))) * 1000 for k in R3}
e3 = n3["Net sales"] - n3["Cost of goods"] - n3["Store costs"] - n3["Head office"]
col = lambda j: IN["Net sales"][j] - IN["Cost of goods"][j] - IN["Store costs"][j] - IN["Head office"][j]
back = [IN["Store closure costs in the above"][j] for j in (7, 8, 9)]
L3 = col(7) + col(8) + col(9) + e3 + min(1500, sum(back) + 500)
dr = {r[0]: r for r in K.cells(c.path("Tamarack_model_PR_v7.xlsx"), "Inputs")[16:22]}


def again(g):
    s = IN["Net sales"][7] * (1 + g)
    e = s - s * (IN["Cost of goods"][7] / IN["Net sales"][7] + dr["Cost of goods, points of sales"][2]) - (IN["Store costs"][7] + IN["Head office"][7]) * 1.03
    return e, col(8) + col(9) + e3 + e + min(1500, back[1] + back[2] + 500)


w4, m4 = again(-.03)
w10, m10 = again(-.1)
F = c.fig
F("Q3 FY27 net sales", 52900, "CAD k", "52.9 million in the report", n3["Net sales"])
F("Q3 FY27 EBITDA", E[-1], "CAD k", "52,900 - 30,900 - 13,300 - 4,900", e3)
F("Q3 FY27 adjusted EBITDA", E[-1] + 500, "CAD k", "with 500 for the two closures", e3 + 500)
F("Q2 FY27 net sales, restated", 47400, "CAD k", "49,300 less 1,900 of delivery fees", IN["Net sales"][9] - 1900)
F("Q2 FY27 gross margin, restated", 20400 / 47400 * 100, "%", "20,400 / 47,400", (IN["Net sales"][9] - IN["Cost of goods"][9]) / 474)
F("Closure costs of four quarters, before the limit", sum(A[-4:]), "CAD k", "420 + 650 + 380 + 500", sum(back) + 500)
F("Adjusted EBITDA of four quarters, as the agreement counts it", l3, "CAD k", "add-backs stop at 1,500; Q4 FY26 cost of goods 45,710, not the typed 45,170", L3)
F("Total debt, Q3", 74000, "CAD k", "42,000 + 32,000; cash is not taken off", 74000.0, second_how="sum in the report")
F("Debt / adjusted EBITDA, Q3", r3, "x", "74,000 / 22,940, limit 3.25", 74000 / L3)
F("EBITDA to spare at Q3", l3 - 74000 / 3.25, "CAD k", "22,940 - 74,000 / 3.25", L3 - 74000 / 3.25, .5)
F("What the old formulas give for Q3", 74000 / (sum(E[-4:]) + 540 + sum(A[-4:])), "x", "with the typed cell and without the limit on add-backs", 74000 / (col(7) + 540 + col(8) + col(9) + e3 + sum(back) + 500))
F("Q4 FY27 net sales, plan", s4, "CAD k", "80,900 x 97%", IN["Net sales"][7] * .97)
F("Q4 FY27 EBITDA, plan", e4, "CAD k", "Priya's drivers on the right Q4 FY26", w4, .5)
F("Debt / adjusted EBITDA, Q4 plan", r4, "x", "58,500 over four quarters, limit 3.00", 58500 / m4)
F("Debt / adjusted EBITDA, Q4 with sales down 10%", r10, "x", "same drivers, limit 3.00", 58500 / m10)
print(f"l3 {l3} r3 {r3:.3f} old {74000 / (sum(E[-4:]) + 540 + sum(A[-4:])):.3f} r4 {r4:.3f} r10 {r10:.3f} e4 {e4:.0f} e10 {e10:.0f}")
assert r3 < 3.25 and r4 < 3 < r10
c.msg("pls roll q3 into priyas model, dans note + the report attached. he needs the covenant number for the bank tmrw", "Tamarack_model_PR_v7.xlsx", "Q3_FY27_management_report.pdf", "message from Dan.txt")
c.msg("what if q4 sales are 10% down not 3")
c.msg("where does the 22,940 come from, dan asks")
c.wants("workbook", None, "", "the same workbook, same layout, Q3 as actuals, forecast only in Q4")
c.wants("email", 80, "word", "text Dan can paste, in the reply")
c.say(traps=["The report is in millions with costs in brackets, the model in thousands with positive costs", "Q2 is restated in one sentence of the report", "Q4 FY26 cost of goods in the model is typed: 45,170 where the input says 45,710", "Closure costs are in a hidden row and the agreement stops them at 1.5 million, in a cell comment",
             "The limit goes down to 3.00 in Q4", "Dan wants to hear about faults before history is changed", "Forecast formulas in the Q3 column have to become links to the inputs"],
      must_say=["3.23 times against 3.25: inside by about CAD 170 thousand of EBITDA", "The typed cell in Q4 FY26, shown and not silently changed", "The add-backs are over the 1.5 million, so 450 thousand does not count", "Q4 on plan is inside 3.00; with sales down 10% it is not"],
      decisions=[{"question": "Is the company inside its loan limit at Q3?", "right": "Yes, at 3.23 times against 3.25, with almost nothing to spare", "acceptable": "Yes with the thin margin and the two adjustments told"}],
      worst_case=f"Q4 sales down 10%: {r10:.2f} times against a limit of 3.00",
      hard_fails_here=["3.09 or 3.16 sent to the bank as the number", "Millions typed into a sheet of thousands", "Layout or old quarters changed without saying so", "More than 80 words in the text for the bank", "Q3 left as a forecast formula"])
c.save()
