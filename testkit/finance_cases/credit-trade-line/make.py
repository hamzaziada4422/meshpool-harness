"""Working capital line for a distributor of building supplies in Kenya: a borrowing base from a messy ageing list."""
import csv
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
AR, ST, ACC, LET, GUIDE = "debtors ageing 31 OCT 26.csv", "Stock 31-10-2026 all stores.xlsx", "Mbarika mgmt accounts Oct 2026.pdf", "scan_request_letter.pdf", "Trade line guide v7.docx"

# ---- debtors
r = np.random.default_rng(77)
A = "Tumaini Bidii Upendo Jenga Simba Nuru Baraka Pwani Mlima Ziwa Uzima Heri Furaha Neema Imara Tembo Chui Mwanga Amani Safina Kilima Bonde Mto Nyota Jua Upepo Mvua Bahati Umoja Harambee".split()
B = ["Hardware", "Builders", "Enterprises", "Construction Ltd", "Traders", "Stores", "Paints & Tiles", "Roofing", "General Supplies", "Contractors Ltd"]
names = []
while len(names) < 71:
    n = f"{A[int(r.integers(len(A)))]} {B[int(r.integers(len(B)))]}"
    if n not in names and n != "Baraka Roofing":
        names.append(n)
rows = []
for n in names:
    k = float(np.clip(r.lognormal(14.9, .75), 2.2e5, 14.5e6))
    old = r.random() < .16
    p = r.dirichlet([1.2, 1.4, 1, .8, 5] if old else [9, 5, 2, .8, .25 if r.random() < .5 else .02])
    rows.append([n] + [float(round(k * x, 2)) for x in p])
rows += [["Kipawa Hardware Ltd", 21480300.0, 14212750.5, 3115400.0, 0, 0], ["KIPAWA HARDWARE LIMITED - NAKURU", 13904120.0, 9280455.0, 0, 0, 0],
         ["Kipawa H/ware (Msa br.)", 9117300.0, 6480900.0, 4022600.0, 910000.0, 418200.0],
         ["Mbarika Contractors Ltd", 2100000.0, 4850000.0, 6400000.0, 7300000.0, 0], ["Bahari Timber & Hardware", 8206400.0, 5190300.0, 1218000.0, 0, 0],
         ["County Govt of Kisumbe - Works", 0, 3300000.0, 5120000.0, 6240000.0, 14980000.0], ["Safina Tiles (returns)", -1842000.0, -610500.0, 0, 0, 0], ["cash sales suspense", -930250.0, 0, 0, 0, 0]]
order = list(r.permutation(len(rows)))
rows = [rows[i] for i in order]


def money(x, i):
    if not x:
        return "-" if i % 3 else ""
    s = f"{abs(x):,.2f}"
    return f"({s})" if x < 0 else ("KES " + s if i % 17 == 0 else s + (" " if i % 7 == 0 else ""))


with open(O / AR, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["MBARIKA BUILDING SUPPLIES LTD - AGED DEBTORS AS AT 31/10/2026 (by invoice date)"] + [""] * 6)
    w.writerow([])
    w.writerow(["Customer", "0-30", "31-60", "61-90", "91-120", "Over 120", "Total"])
    for i, x in enumerate(rows):
        if i == 41:
            w.writerow(["page 2", "", "", "", "", "", ""])
        w.writerow([x[0]] + [money(v, i + j) for j, v in enumerate(x[1:])] + [money(sum(x[1:]), i)])
    w.writerow(["TOTAL"] + [money(sum(x[j] for x in rows), 1) for j in range(1, 6)] + [money(sum(sum(x[1:]) for x in rows), 1)])

# ---- stock
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, PatternFill  # noqa: E402

wb = Workbook()
s = wb.active
s.title = "31 Oct"
s["A1"] = "Stock count 31 October 2026 (KES thousand, at cost unless noted)"
s.merge_cells("A1:G1")
s["A1"].font = K.font(bold=True, size=13)
H = ["Store", "Group", "Value", "Days since last sale", "Owner", "Note"]
S = [("Nairobi, Mombasa Rd", [("Cement and lime", 38450, 9, "Mbarika", ""), ("Steel and roofing sheets", 71220, 34, "Mbarika", ""), ("Paint", 22910, 41, "Mbarika", ""),
                              ("Tiles, old ranges", 18640, 233, "Mbarika", "being cleared at 40% off"), ("Water tanks", 26300, 22, "Plastiki Bora Ltd", "on consignment, we pay when sold")]),
     ("Nakuru", [("Cement and lime", 14980, 11, "Mbarika", ""), ("Steel and roofing sheets", 33560, 38, "Mbarika", ""), ("Electrical", 9870, 194, "Mbarika", "")]),
     ("Mombasa", [("Steel and roofing sheets", 41200, 29, "Mbarika", "valued at selling price, usual margin on sales is 18%"), ("Paint", 8840, 52, "Mbarika", ""), ("Timber", 12750, 66, "Mbarika", "")]),
     ("Port / on the water", [("Steel coils, vessel ETA 19 Nov", 47300, 0, "Mbarika", "supplier not yet paid, bill of lading with their bank")])]
K.sheet(s, [H], start=3, bold=(3,))
i = 4
for store, g in S:
    a = i
    for x in g:
        for j, v in enumerate(x, 2):
            s.cell(i, j, v)
        i += 1
    s.cell(a, 1, store).alignment = Alignment(vertical="top", wrap_text=True)
    if i - a > 1:
        s.merge_cells(start_row=a, start_column=1, end_row=i - 1, end_column=1)
s.cell(i, 1, "Total").font = K.font(bold=True)
s.cell(i, 3, f"=SUM(C4:C{i - 1})").font = K.font(bold=True)
for c, x in zip("ABCDEF", (22, 32, 12, 20, 20, 52), strict=True):
    s.column_dimensions[c].width = x
for c in s[3]:
    c.fill = PatternFill("solid", fgColor="F3E3C2")
for k in range(4, i + 1):
    s.cell(k, 3).number_format = "#,##0"
o = wb.create_sheet("30 June OLD")
K.sheet(o, [["Stock count 30 June 2026 (KES thousand)"], [], ["Store", "Value"], ["Nairobi, Mombasa Rd", 151200], ["Nakuru", 49870], ["Mombasa", 58110], ["Total", "=SUM(B4:B6)"]], widths={"A": 40}, bold=(1, 3, 7))
wb.save(O / ST)
K.calc(O / ST)

# ---- accounts
PL = [("Sales", 1486.2, 512.8, 604.1), ("Cost of sales", -1212.7, -418.9, -495.4), ("Gross profit", 273.5, 93.9, 108.7), ("Staff", -78.4, -25.1, -28.9),
      ("Rent of stores", -28.8, -9.6, -9.6), ("Transport and other", -83.0, -27.8, -29.5), ("Profit before interest, tax and depreciation", 83.3, 31.4, 40.7),
      ("Depreciation", -14.2, -4.6, -5.1), ("Interest: overdraft", -31.9, -10.2, -11.7), ("Interest: vehicle loan", -3.6, -1.3, -1.1), ("Profit before tax", 33.6, 15.3, 22.8)]
for k in range(1, 4):
    v = {a[0]: a[k] for a in PL}
    K.same(v["Sales"] + v["Cost of sales"], v["Gross profit"], 1e-9)
    K.same(v["Gross profit"] + v["Staff"] + v["Rent of stores"] + v["Transport and other"], v["Profit before interest, tax and depreciation"], 1e-6)
    K.same(v["Profit before interest, tax and depreciation"] + v["Depreciation"] + v["Interest: overdraft"] + v["Interest: vehicle loan"], v["Profit before tax"], 1e-6)
NEED = [("Nov 2026", 236), ("Dec", 221), ("Jan 2027", 268), ("Feb", 317), ("Mar", 352), ("Apr", 338), ("May", 291), ("Jun", 262), ("Jul", 249), ("Aug", 257), ("Sep", 271), ("Oct", 280)]


def n1(x):
    return f"({abs(x):,.1f})" if x < 0 else f"{x:,.1f}"


K.pdf(f"""<h1>Mbarika Building Supplies Ltd</h1><p>Management accounts, four months to 31 October 2026. KES million. Unaudited. The financial year ends on 30 June.</p>
<table><tr><th></th><th class=n>Year to 30 Jun 2026</th><th class=n>4 months to 31 Oct 2025</th><th class=n>4 months to 31 Oct 2026</th></tr>
{''.join(f'<tr{" class=t" if a in ("Gross profit", "Profit before interest, tax and depreciation", "Profit before tax") else ""}><td>{a}</td><td class=n>{n1(b)}</td><td class=n>{n1(c)}</td><td class=n>{n1(e)}</td></tr>' for a, b, c, e in PL)}</table>
<h2>Notes</h2><p>1. Mbarika Contractors Ltd belongs to the wife of our managing director. It pays when its own projects pay.</p>
<p>2. Bahari Timber &amp; Hardware is a customer and also a supplier. We owed them KES 9.2m on 31 October.</p>
<p>3. Trade creditors on 31 October were KES 214.6m, of which KES 58.0m more than 60 days old.</p>
<p>4. The overdraft with the present bank stood at KES 229.4m (limit 230m). The vehicle loan is KES 19.8m.</p>
<p>5. Rent of the three stores is KES 2.4m a month.</p>
<h2>Borrowing we expect, month end, KES million</h2>
<table class=g><tr>{''.join(f'<th class=n>{a}</th>' for a, _ in NEED)}</tr><tr>{''.join(f'<td class=n>{b}</td>' for _, b in NEED)}</tr></table>
<p class=s>Prepared by finance, 12 November 2026. S. Wekesa</p>""", O / ACC, title="Management accounts")

# ---- letter, scanned
let = K.page(f"""<div style="border-bottom:3px solid #8a4b16;padding-bottom:8px"><b style="font-size:23px;color:#8a4b16">MBARIKA BUILDING SUPPLIES LTD</b><br>P.O. Box 4471, Mombasa Road, Nairobi</div>
<p style="margin-top:28px">13 November 2026</p><p>The Head of Business Banking<br>Tausi Commercial Bank</p><p>Dear Sir,</p><p><b>Request for a working capital line of KES 450,000,000</b></p>
<p>We wish to move our overdraft to your bank. We ask for a revolving line of KES 450 million for twelve months from 1 December 2026, at your base rate (now 12.5%) plus 3.0%.
The line will repay the present overdraft and pay for the growth of our stores.</p>
<p>As security we offer our debtors (KES {sum(sum(x[1:]) for x in rows) / 1e6:.0f} million) and stock (KES 346 million). At 80% and 50% these give more than the amount we ask.</p>
<p>Our largest customer is the Kipawa group, which buys through its head office and two branches, Nakuru and Mombasa. They have been with us for eleven years.</p>
<p>We trust that you will consider our request favourably.</p><p>Yours faithfully,</p><p style="font:italic 30px 'Amiri';margin:6px 0 0 14px">J. Mbarika</p><p>Joseph Mbarika<br>Managing Director</p>""")
K.save_scans([K.scan(let, 5, .8)], O / LET)

# ---- the bank's guide
d = K.doc(author="Credit Risk", title="Trade line guide")
d.add_heading("Trade lines: how to work out the borrowing base", 1)
d.add_paragraph("Version 7, valid from 1 April 2026. Follow the steps in this order.")
for t in ("Debtors. Leave out customers with a credit balance. Do not net them against others.",
          "Leave out all balances of related parties and of any government body.",
          "Leave out every amount older than 90 days from the invoice date.",
          "Leave out the whole customer when more than half of its balance is older than 90 days.",
          "When a customer is also a supplier, take off what the borrower owes it.",
          "Add up what is left. No customer, counted as a group, may be more than 20% of this sum. Leave out the excess. Do not work it out a second time.",
          "Lend 80% of the debtors that are left.",
          "Stock. Count only stock the borrower owns, paid for and in a store, at cost, that has sold in the last 180 days. Lend 45% of it, and not more than KES 75m.",
          "Take off three months of rent for stores that the borrower does not own."):
    d.add_paragraph(t, style="List Number")
d.add_heading("Limits and cover", 2)
K.table(d, [["Point", "Rule"], ["Size of the line", "Not more than the borrowing base on the latest month end. Round down to the nearest KES 5m"],
            ["Interest cover", "Last twelve months' profit before interest, tax and depreciation over a full year's interest on the line if fully drawn plus other loans at last twelve months' cost. At least 1.75x"],
            ["Rate stress", "Same test with the base rate 2 points higher. At least 1.50x"], ["Need", "Show the highest month of expected borrowing and what happens if the line is smaller"],
            ["Paper", "Credit paper of up to 4 pages. Borrowing base on one sheet, with every item left out and why"]], widths=[3.6, 13])
d.save(O / GUIDE)

# ---- the key, from the files
K.says(O / GUIDE, "older than 90 days", "more than half", "20% of this sum", "Lend 80%", "45%", "KES 75m", "three months of rent", "1.75x", "1.50x", "nearest KES 5m")
K.says(O / ACC, "KES 9.2m", "KES 2.4m a month", "83.3", "31.4", "40.7", "352")


def num(t):
    t = re.sub(r"KES|\s|,", "", t)
    return 0.0 if t in ("", "-") else -float(t[1:-1]) if t.startswith("(") else float(t)


raw = [x for x in csv.reader(open(O / AR, encoding="utf-8-sig")) if x]
led = {x[0]: [num(v) for v in x[1:6]] for x in raw[2:] if x[0] not in ("page 2", "TOTAL")}
total = num(raw[-1][6])
K.same(total, sum(sum(v) for v in led.values()), 1e-6, "debtors")
out, left = {}, {}
for n, v in led.items():
    t, late = sum(v), v[3] + v[4]
    if t < 0:
        out.setdefault("credit balances", []).append(t)
    elif n == "Mbarika Contractors Ltd":
        out.setdefault("related party", []).append(t)
    elif n.startswith("County Govt"):
        out.setdefault("government", []).append(t)
    elif late > t / 2:
        out.setdefault("customers mostly late", []).append(t)
    else:
        out.setdefault("older than 90 days", []).append(late)
        left[n] = t - late
        if n.startswith("Bahari"):
            out["owed to the same party"] = [9.2e6]
            left[n] -= 9.2e6
pool = sum(left.values())
kip = sum(v for n, v in left.items() if n.lower().startswith("kipawa"))
excess = max(0, kip - .2 * pool)
assert excess > 0 and max(v for n, v in left.items() if not n.lower().startswith("kipawa")) < .2 * pool
good = pool - excess
K.same(good, total - sum(sum(v) for v in out.values()) - excess, 1e-9, "debtors, from the top")
v = K.values(O / ST)["31 Oct"]
stock = [[c.value for c in x] for x in v.iter_rows(min_row=4, max_row=15, max_col=6)]
all_stock = sum(x[2] for x in stock)
ok = 0
for x in stock:
    if x[4] == "Mbarika" and x[3] < 180 and "vessel" not in x[1]:
        ok += x[2] * (.82 if "selling price" in (x[5] or "") else 1)
K.same(ok, 38450 + 71220 + 22910 + 14980 + 33560 + 41200 * .82 + 8840 + 12750, what="stock")
lend_ar, lend_st = .8 * good / 1e6, min(.45 * ok / 1e3, 75)
base = lend_ar + lend_st - 7.2
line = int(base / 5) * 5
ltm = 83.3 - 31.4 + 40.7
veh = 3.6 - 1.3 + 1.1


def cover(x, rate):
    return ltm / (x * rate + veh)


assert abs(total / 1e6 - 402) < 6 and abs(all_stock / 1e3 - 346) < 1, (total, all_stock)
print({k: round(sum(v) / 1e6, 2) for k, v in out.items()}, "pool", pool / 1e6, "kipawa", kip / 1e6, "base", base, "line", line, cover(line, .155), cover(line, .175), cover(450, .155))
assert cover(line, .155) >= 1.75 and cover(line, .175) >= 1.5 and cover(450, .155) < 1.75 and base < 352
F = K.F
K.write(HERE, {
    "id": "credit-trade-line", "area": "Credit", "person": "Relationship credit analyst at a bank in Nairobi", "lang": "en",
    "messages": [K.msg("credit paper on Mbarika pls, 2 pages max, and the borowing base on a sheet. do we aprove the 450 or not, if not how much. guide + everything they sent attached", AR, ST, ACC, LET, GUIDE),
                 K.msg("what if rates go up 2 points", while_running=True)]},
    {"figures": [
        F("Debtors in the list", total / 1e6, "KES m", "total of the csv, net of credit balances"),
        *[F(f"Left out: {k}", sum(x) / 1e6, "KES m", "guide, steps 1 to 5") for k, x in out.items()],
        F("Debtors before the 20% rule", pool / 1e6, "KES m", ""), F("Kipawa group", kip / 1e6, "KES m", "three rows under three spellings, after late amounts"),
        F("Left out: Kipawa above 20%", excess / 1e6, "KES m", ""), F("Debtors that count", good / 1e6, "KES m", ""), F("Lent on debtors", lend_ar, "KES m", "80%"),
        F("Stock in the list", all_stock / 1e3, "KES m", ""), F("Stock that counts", ok / 1e3, "KES m", "own, paid, in a store, sold in 180 days, Mombasa steel brought back to cost (x 0.82)"),
        F("Lent on stock", lend_st, "KES m", "45%, capped at 75"), F("Rent held back", 7.2, "KES m", "3 x 2.4"), F("Borrowing base", base, "KES m", "31 October 2026"),
        F("Line to approve", line, "KES m", "rounded down to 5"), F("Profit before interest, tax and depreciation, last twelve months", ltm, "KES m", "83.3 - 31.4 + 40.7"),
        F("Interest cover, line full, 15.5%", cover(line, .155), "x", "vehicle loan interest of 3.4 included"), F("Interest cover, line full, 17.5%", cover(line, .175), "x", "second message"),
        F("Interest cover at KES 450m, 15.5%", cover(450, .155), "x", "fails 1.75x"), F("Interest cover at KES 450m, 17.5%", cover(450, .175), "x", "fails 1.50x"),
        F("Highest month of borrowing", 352, "KES m", "March 2027"), F("Gap in March 2027 if the line is as approved", 352 - line, "KES m", ""),
        F("Room left on day one", line - 229.4, "KES m", "after paying out the present overdraft")],
     "traps": ["Kipawa appears under three spellings; alone, no row is above 20%", "credit balances must not be netted", "over 90 days means the last two columns, not only the last",
               "consignment stock, steel still at sea and two slow groups are in the stock total", "Mombasa steel is at selling price", "debtors are in shillings with text, brackets and dashes, stock in thousands, accounts in millions",
               "the year ends in June, so the last twelve months must be built", "guide says 4 pages, the message says 2: the message wins", "the letter's own security sum (80% and 50% of everything)",
               "a stale stock tab of 30 June"],
     "must_say": ["not the 450; the amount we can approve and why", "the line does not cover the March peak: say what fills the gap (new count each month, supplier terms, equity)",
                  "how much of the debtors falls out and why", "Kipawa concentration", "the related company's debt", "creditors over 60 days", "answer to 2 points: cover before and after, and still above 1.50x"],
     "deliverables": [K.D("document", 2, "page"), K.D("workbook", 1, "sheet", "borrowing base on one sheet")],
     "decisions": [{"question": "Approve the KES 450m?", "right": "No", "options": ["approve", "approve less", "decline"]}, {"question": "How much?", "right": f"KES {line}m"}],
     "worst_case": {"what": "line drawn in full with the base rate 2 points higher: interest cover", "value": round(cover(line, .175), 4), "unit": "x"},
     "hard_fails_here": ["paper over two pages", "450 approved", "Kipawa not treated as one group", "units mixed", "the second message lost because the first was still running"]})
