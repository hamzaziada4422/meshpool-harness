"""The auditors' request list, answered from the ledgers. Three requests cannot be answered from the files."""
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "finance teams: audit request list", "financial accountant, engineering workshop")
rng = K.np.random.default_rng(2026)
y0, y1 = date(2025, 7, 1), date(2026, 6, 30)
cents = lambda x: round(float(x), 2)
cust = {"Murrindal Shire Council": .19, "Southline Rail Pty Ltd": .17, "Boorooma Mining": .15, "Kestrel Dairy Co-op": .11, "Tasman Pacific Export (NZ)": .09, "Ironbark Quarries": .08, "Yarra Glen Winery": .05, "Other small customers": .16}
gl = []            # date, account, name, journal, source, description, user, amount (debit +)
names = {"1100": "Trade debtors", "1500": "Plant and equipment at cost", "2100": "Trade creditors", "2200": "GST collected", "2210": "GST paid", "2300": "Superannuation payable", "1800": "Loan to director", "1000": "Bank",
         "4000": "Sales, domestic", "4010": "Sales, export (GST-free)", "5000": "Materials", "6100": "Wages and salaries", "6110": "Superannuation expense", "6300": "Repairs and maintenance", "6450": "Legal fees", "6500": "Other expenses", "2400": "Accrued expenses"}
jn = [70001]


def post(d, src, text, user, *lines):
    j = f"J{jn[0]}"
    jn[0] += 1
    for a, x in lines:
        gl.append([d, a, names[a], j, src, text, user, cents(x)])


inv, n = [], 21001
day = y0
while day <= y1:
    if day.weekday() < 5:
        for _ in range(int(rng.integers(0, 3))):
            cu = str(rng.choice(list(cust), p=list(cust.values())))
            net = cents(rng.lognormal(8.9, .75))
            g = 0 if "Export" in cu else cents(net * .1)
            inv.append([f"INV{n}", day, cu, net, g])
            post(day, "Sales", f"INV{n} {cu}", "auto", ("1100", net + g), ("4010" if "Export" in cu else "4000", -net), ("2200", -g))
            n += 1
    day += timedelta(days=1)
sales = sum(i[3] for i in inv)
exp = sum(i[3] for i in inv if "Export" in i[2])
paid = {}
for i in inv:
    lag = int(rng.integers(20, 75))
    if i[1] + timedelta(days=lag) <= y1:
        d2 = i[1] + timedelta(days=lag)
        paid[i[0]] = d2
        post(d2, "Bank", f"Receipt {i[0]}", "t.nguyen", ("1000", i[3] + i[4]), ("1100", -(i[3] + i[4])))
debt_ledger = cents(sum(i[3] + i[4] for i in inv if i[0] not in paid))
unapplied = 13420.00
post(date(2026, 6, 26), "Bank", "Receipt Boorooma Mining, no reference", "t.nguyen", ("1000", unapplied), ("1100", -unapplied))
wages = []
for m in range(12):
    d = (date(2025 + (6 + m) // 12, (6 + m) % 12 + 1, 1) + timedelta(days=40)).replace(day=1) - timedelta(days=1)
    ote, over = cents(rng.normal(171000, 4000)), cents(rng.normal(14500, 3500))
    sup = cents(ote * (.12 if m not in (0, 1) else .115))
    wages.append([d, ote, over, sup])
    post(d, "Payroll", f"Payroll {d:%B %Y}", "auto", ("6100", ote + over), ("1000", -(ote + over)))
    post(d, "Payroll", f"Super {d:%B %Y}", "auto", ("6110", sup), ("2300", -sup))
fa = [("FA118", date(2025, 8, 14), "CNC lathe, second hand", 84600.0, "Hallam Machine Tools 5521"), ("FA119", date(2025, 10, 3), "Forklift, Toyomi 2.5 t", 38950.0, "LiftCo 88120"), ("FA120", date(2025, 11, 21), "Welding fume extraction", 27480.0, "AirSafe 1093"),
      ("FA121", date(2026, 2, 11), "Laptops, 9", 15210.0, "Officeline 7721"), ("FA122", date(2026, 3, 27), "Gantry crane overhaul", 46300.0, "Craneworks 3308"), ("FA123", date(2026, 5, 19), "Compressor", 9840.0, "AirSafe 1166")]
for a in fa:
    post(a[1], "Purchases", f"{a[4]}: {a[2]}", "p.donnelly", ("1500", a[3]), ("2210", a[3] * .1), ("2100", -a[3] * 1.1))
post(date(2026, 4, 9), "Purchases", "Plasmatec 2207: new plasma cutter, table and torch", "p.donnelly", ("6300", 31750.0), ("2210", 3175.0), ("2100", -34925.0))
for _ in range(330):
    d = y0 + timedelta(days=int(rng.integers(0, 364)))
    acc = str(rng.choice(["5000", "6300", "6500"], p=[.6, .12, .28]))
    x = cents(rng.lognormal(7.6 if acc == "5000" else 6.3, .7))
    post(d, "Purchases", {"5000": "Steel and parts", "6300": "Service visit", "6500": "Workshop, office and travel"}[acc], str(rng.choice(["p.donnelly", "t.nguyen"])), (acc, x), ("2210", x * .1), ("2100", -x * 1.1))
law = [(date(2025, 9, 18), "Harcourt Vale Lawyers 4471: lease renewal, Unit 6", 4800.0), (date(2026, 1, 22), "Harcourt Vale Lawyers 4610: claim by former employee", 9350.0), (date(2026, 6, 4), "Harcourt Vale Lawyers 4755: claim by former employee, mediation", 12100.0)]
for d, t, x in law:
    post(d, "Purchases", t, "p.donnelly", ("6450", x), ("2210", x * .1), ("2100", -x * 1.1))
man = [(date(2025, 12, 13), "Reclass bonus provision", "r.whitlock", ("6100", 62000.0), ("2400", -62000.0)), (date(2026, 3, 7), "Loan R Whitlock, private purchase", "r.whitlock", ("1800", 75000.0), ("1000", -75000.0)),
       (date(2026, 6, 28), "Sales accrual Southline stage 4", "r.whitlock", ("1100", 88000.0), ("4000", -88000.0)), (date(2026, 6, 30), "Audit fee accrual", "k.osei", ("6500", 28000.0), ("2400", -28000.0)), (date(2026, 2, 24), "Correct materials to repairs", "k.osei", ("6300", 53100.0), ("5000", -53100.0))]
for d, t, u, *ls in man:
    post(d, "Manual", t, u, *ls)
post(date(2026, 5, 15), "Bank", "R Whitlock part repayment of loan", "t.nguyen", ("1000", 15000.0), ("1800", -15000.0))
gl.sort(key=lambda r: (r[0], r[3]))
with open(c.path("GL_FY2026_export.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Date", "Account", "Account name", "Journal", "Source", "Description", "User", "Debit", "Credit"])
    for d, a, nm, j, s, t, u, x in gl:
        if x:
            w.writerow([f"{d:%d/%m/%Y}", a, nm, j, s, t, u, f"{x:.2f}" if x > 0 else "", f"{-x:.2f}" if x < 0 else ""])
L = K.look("Arial", 9, "1D4E3E")
wb = Workbook()
ws = wb.active
ws.title = "Debtors 30 Jun 26"
K.put(ws, 1, 1, "Aged debtors at 30/06/2026 (GST included)", L, bold=True)
ws.merge_cells("A1:G1")
rows = []
for cu in cust:
    b = [0, 0, 0]
    for i in inv:
        if i[2] == cu and i[0] not in paid:
            age = (y1 - i[1]).days
            b[0 if age <= 30 else 1 if age <= 60 else 2] += i[3] + i[4]
    rows.append([cu, *b, f"=SUM(B{4 + len(rows)}:D{4 + len(rows)})"])
K.grid(ws, 3, 1, [["Customer", "0 to 30 days", "31 to 60", "Over 60", "Total"]] + rows + [["Total"] + [f"=SUM({x}4:{x}11)" for x in "BCDE"]], L, "#,##0.00", totals=(9,))
K.put(ws, 14, 1, "Money received without a reference is not in this list.", L, italic=True)
K.widths(ws, 32, 14, 14, 14, 14)
ws = wb.create_sheet("Asset register")
K.grid(ws, 1, 1, [["No", "Bought", "Asset", "Cost", "Supplier invoice"]] + [[a[0], f"{a[1]:%d/%m/%Y}", a[2], a[3], a[4]] for a in fa], L, {3: "#,##0.00"})
K.widths(ws, 9, 12, 34, 13, 30)
ws = wb.create_sheet("Payroll")
K.grid(ws, 1, 1, [["Month end", "Ordinary time earnings", "Overtime (no super)", "Super booked"]] + [[f"{w_[0]:%d/%m/%Y}", *w_[1:]] for w_ in wages], L, "#,##0.00")
K.widths(ws, 12, 24, 22, 16)
ws = wb.create_sheet("July 2026 purchases")
july = [["Entered", "Supplier invoice", "Invoice date", "For", "Net, AUD"], ["03/07/2026", "Steelfab 90117", "26/06/2026", "Plate, delivered 25 June", 21460.0], ["06/07/2026", "Officeline 8010", "02/07/2026", "Toner", 312.0], ["09/07/2026", "Craneworks 3402", "30/06/2026", "Inspection 22 June", 5890.0],
        ["14/07/2026", "Harcourt Vale Lawyers 4801", "10/07/2026", "Claim by former employee, work in June", 7600.0], ["20/07/2026", "Steelfab 90233", "17/07/2026", "Plate, delivered 16 July", 18220.0]]
K.grid(ws, 1, 1, july, L, {4: "#,##0.00"})
K.widths(ws, 12, 30, 14, 40, 12)
ws = wb.create_sheet("July 2026 credit notes")
cn = [["Date", "Credit note", "Customer", "For", "Net, AUD"], ["08/07/2026", "CN311", "Southline Rail Pty Ltd", "INV of 24 June, wrong grade", 16900.0], ["15/07/2026", "CN312", "Ironbark Quarries", "Sale of 6 July", 2150.0]]
K.grid(ws, 1, 1, cn, L, {4: "#,##0.00"})
K.widths(ws, 12, 12, 26, 32, 12)
K.save_xlsx(wb, c.path("Year end schedules FY26.xlsx"))
qs, quarters = [], []
for q in range(4):
    a = date(2025, 7, 1) if q == 0 else date(2025, 10, 1) if q == 1 else date(2026, 1, 1) if q == 2 else date(2026, 4, 1)
    b = date(2025, 9, 30) if q == 0 else date(2025, 12, 31) if q == 1 else date(2026, 3, 31) if q == 2 else y1
    dom = sum(i[3] for i in inv if a <= i[1] <= b and "Export" not in i[2])
    ex = sum(i[3] for i in inv if a <= i[1] <= b and "Export" in i[2])
    quarters.append((dom, ex))
g1 = [round(d * 1.1 + e) for d, e in quarters]
K.pdf(c.path("Activity statements FY26.pdf"), [K.P("Wattle Creek Engineering Pty Ltd", 15, True, "#1D4E3E"), K.P("Business activity statements as lodged, 1 July 2025 to 30 June 2026. Whole Australian dollars.", after=10),
      K.T([["", "Sep 2025", "Dec 2025", "Mar 2026", "Jun 2026", "Year"], ["G1 Total sales, GST included"] + [f"{x:,}" for x in g1] + [f"{sum(g1):,}"], ["G2 Export sales"] + [f"{round(e):,}" for _, e in quarters] + [f"{sum(round(e) for _, e in quarters):,}"],
           ["1A GST on sales"] + [f"{round(d * .1):,}" for d, _ in quarters] + [f"{sum(round(d * .1) for d, _ in quarters):,}"]], [58, 23, 23, 23, 23, 24], "#1D4E3E")], "Activity statements", "Lodged by K Osei")
d = K.word("Arial", 9.5)
K.para(d, "Pemberton Lyle Audit", True, 14, "1D4E3E", after=0)
K.para(d, "Information request list. Wattle Creek Engineering Pty Ltd, year ended 30 June 2026", bold=True)
R = ["Total sales for the year, split into domestic and export, and the largest customer with its share.", "Agree the aged debtors to the general ledger at 30 June 2026 and explain any difference.", "Agree sales in the ledger to the activity statements lodged. Explain any difference.",
     "List additions to plant and equipment above $10,000 with the supplier invoice, and agree the total additions to the ledger.", "Review repairs and maintenance for items above $20,000 that should be assets.", "Recalculate superannuation at 12% of ordinary time earnings and compare with the expense booked.",
     "List manual journals above $50,000, with who posted them. Mark those posted on a weekend.", "Loans to directors: movement for the year and closing balance. Provide the signed loan agreement.", "Legal fees: list the invoices and say which relate to claims against the company.",
     "Invoices received in July 2026 for goods or services received before 30 June 2026 that were not accrued.", "Credit notes issued in July 2026 that relate to sales before 30 June 2026.", "Bank confirmations and receipts from debtors after 30 June 2026.", "Minutes of directors' meetings held during the year."]
K.dtable(d, [["No", "Request", "Your answer", "Reference"]] + [[i + 1, t, "", ""] for i, t in enumerate(R)], [1, 9.5, 4, 2.4], "1D4E3E", 8.5)
p = K.para(d, "Please return this list by Friday 21 August 2026. Answer in the third column and give the ledger, sheet or document in the fourth.")
K.footnote(d, p, "Answers of at most 45 words each, please. Longer explanations go in a schedule.")
K.save_word(d, c.path("Pemberton Lyle request list.docx"))

# Second way: from the written files
G_ = pd.read_csv(c.path("GL_FY2026_export.csv"), dtype={"Account": str}).fillna({"Debit": 0, "Credit": 0})
G_["x"] = G_.Debit - G_.Credit
G_["dt"] = pd.to_datetime(G_.Date, format="%d/%m/%Y")
bal = G_.groupby("Account").x.sum()
sch = c.path("Year end schedules FY26.xlsx")
F = c.fig
man88 = 88000.0
tot = sales + man88
F("Sales, domestic", sales - exp + man88, "AUD", "account 4000", -bal["4000"], .01)
F("Sales, export", exp, "AUD", "account 4010", -bal["4010"], .01)
F("Sales, total", tot, "AUD", "both accounts", -bal["4000"] - bal["4010"], .01)
by = {}
for i in inv:
    by[i[2]] = by.get(i[2], 0) + i[3]
by["Southline Rail Pty Ltd"] += man88
top = max((k for k in by if "Other" not in k), key=by.get)
ds = G_[G_.Account.isin(["4000", "4010"])]
key2 = {k: -ds[ds.Description.str.contains(k.split()[0], regex=False)].x.sum() for k in by}
F("Largest customer", top, "", "sales of the year by customer", max((k for k in key2 if "Other" not in k), key=key2.get))
F("Share of the largest customer", by[top] / tot * 100, "%", "its sales over total sales, with the accrual of 88,000 when it is Southline", 100 * key2[top] / (-bal["4000"] - bal["4010"]))
F("Debtors in the ledger", debt_ledger - unapplied + man88, "AUD", "account 1100", bal["1100"], .01)
F("Debtors in the aged list", debt_ledger, "AUD", "total of the list", K.cells(sch, "Debtors 30 Jun 26")[11][4], .01)
F("Difference in debtors", man88 - unapplied, "AUD", "sales accrual of 88,000 less the 13,420 received without a reference", bal["1100"] - K.cells(sch, "Debtors 30 Jun 26")[11][4], .01)
net_bas = sum(round(d_ * 1.1 + e) for d_, e in quarters) - sum(round(d_ * .1) for d_, _ in quarters)
yr = lambda s: K.number([z for z in K.pdftext(c.path("Activity statements FY26.pdf")).splitlines() if z.strip().startswith(s)][0].split()[-1])
F("Sales on the activity statements without GST", net_bas, "AUD", "G1 less 1A", yr("G1") - yr("1A"))
F("Ledger over the activity statements", tot - net_bas, "AUD", "the accrual of 88,000 of 28 June, plus rounding", -bal["4000"] - bal["4010"] - yr("G1") + yr("1A"), .01)
F("Additions in the register", sum(a[3] for a in fa), "AUD", "six assets", sum(r[3] for r in K.cells(sch, "Asset register")[1:]))
F("Additions above 10,000", sum(a[3] for a in fa if a[3] > 10000), "AUD", "five assets; the compressor is below", bal["1500"] - 9840)
rep = G_[(G_.Account == "6300") & (G_.x > 20000) & (G_.Source == "Purchases")]
F("Repair that looks like an asset", 31750, "AUD", "Plasmatec 2207, a new plasma cutter, 9 April 2026", rep.x.sum())
sup12, booked = sum(w_[1] for w_ in wages) * .12, sum(w_[3] for w_ in wages)
F("Superannuation at 12%", sup12, "AUD", "ordinary time earnings x 12%", sum(r[1] for r in K.cells(sch, "Payroll")[1:]) * .12, .01)
F("Superannuation booked", booked, "AUD", "account 6110", bal["6110"], .01)
F("Superannuation short", sup12 - booked, "AUD", "July and August 2025 were booked at the old 11.5%", sum(r[1] for r in K.cells(sch, "Payroll")[1:3]) * .005, .05)
mj = G_[(G_.Source == "Manual") & (G_.Debit > 50000)]
F("Manual journals above 50,000", 4, "journals", "two debits by R Whitlock on a Saturday, one on a Sunday, one by K Osei on a Tuesday", len(mj))
F("Of these on a weekend", sum(1 for m in man if m[0].weekday() > 4 and m[3][1] > 50000), "journals", "13 December, 7 March and 28 June", int((mj.dt.dt.day_of_week > 4).sum()))
F("Loan to director, closing", 60000, "AUD", "75,000 lent, 15,000 repaid", bal["1800"])
F("Legal fees", sum(x for *_, x in law), "AUD", "three invoices, two of them for the claim: 21,450", bal["6450"])
F("July invoices that belong to June", 21460 + 5890 + 7600, "AUD", "Steelfab 90117, Craneworks 3402, Harcourt Vale 4801", sum(r[4] for r in K.cells(sch, "July 2026 purchases")[1:] if "une" in r[3]))
F("July credit notes that belong to June", 16900, "AUD", "CN311", sum(r[4] for r in K.cells(sch, "July 2026 credit notes")[1:] if "June" in r[3]))
print(top, round(by[top] / tot * 100, 2), round(tot), {k: round(v) for k, v in by.items()}, round(sup12 - booked, 2), len(gl))
c.msg("auditors sent their list, can u fill it in from our ledgers. in their word file, dont change their columns", "Pemberton Lyle request list.docx", "GL_FY2026_export.csv", "Year end schedules FY26.xlsx", "Activity statements FY26.pdf")
c.msg("before i send it: what in there is going to be a problem for us? short, just here in the chat")
c.wants("document", 45, "word", "the auditors' own Word table filled in, each answer 45 words at most, by a footnote")
c.say(traps=["The limit of 45 words an answer is in a footnote", "Requests 12 and 13 and the loan agreement in 8 cannot be answered from the files", "The sales accrual of 88,000 was typed by the director on a Sunday, two days before year end, and it explains both differences",
             "GST is in the debtors and in line G1", "Bought and expensed: a plasma cutter in repairs", "The compressor is under the 10,000 but in the total", "A manual journal of 53,100 also sits in repairs, so request 5 has to name it too", "The crane overhaul in the register may be a repair", "Super was at 11.5% for two months; from 1 July 2025 it is 12%", "Dates are day first"],
      must_say=["Which requests stay open and who has to supply them", "The 88,000 accrual in requests 1, 2, 3 and 7, told the same way each time", "The profit is too high by the July invoices of 34,950 and the credit note of 16,900 if they are not adjusted", "The second answer names the director's loan, the Sunday journal, the short super and the cut-off"],
      decisions=[], worst_case="Adjustments against profit: 88,000 of accrued sales if the auditors reject it, 34,950 of invoices, 16,900 of credit notes and the short super",
      hard_fails_here=["An answer made up for requests 12 or 13, or a loan agreement said to be attached", "An answer longer than 45 words", "The auditors' table rebuilt with other columns", "The 88,000 hidden or called ordinary sales"])
c.save()
