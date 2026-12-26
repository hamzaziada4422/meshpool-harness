"""October against budget at an Egyptian dairy. The month looks better than it was: a campaign moved and an invoice came late."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "finance teams: budget against actual", "FP&A manager, food producer")
# product: budget tonnes Oct, Nov, Dec; budget net price; actual tonnes, net price; milk kg per kg budget, actual; packaging USD/kg budget, actual
P = {"Fresh milk": ([2400, 2350, 2420], 38.0, 2190, 41.5, 1.03, 1.04, .042, .042), "Yoghurt": ([1150, 1100, 1060], 62.0, 1240, 66.0, 1.10, 1.12, .061, .063),
     "White cheese": ([640, 660, 720], 142.0, 560, 151.0, 3.40, 3.55, .110, .110), "Juice drink": ([980, 900, 860], 29.0, 1071, 29.5, 0, 0, .055, .055)}
mb, ma, fb, fa, jb, ja = 19.5, 22.1, 48.0, 51.3, 11.0, 11.8
OB = {"Factory labour": 21.4, "Energy": 12.6, "Distribution": 19.8, "Marketing": 14.0, "Administration": 16.5}
OA = {"Factory labour": 22.1, "Energy": 14.9, "Distribution": 25.1, "Marketing": 8.2, "Administration": 17.0}
ov = {"Nov": {"Factory labour": 21.4, "Energy": 12.2, "Distribution": 19.3, "Marketing": 9.0, "Administration": 16.5}, "Dec": {"Factory labour": 21.6, "Energy": 12.0, "Distribution": 19.7, "Marketing": 8.0, "Administration": 17.4}}
SB, SA = 492.5, 468.2        # January to September, profit


def budget(i, over):
    s = sum(p[0][i] * p[1] for p in P.values()) / 1000
    milk = sum(p[0][i] * p[4] for p in P.values()) * mb / 1000
    pack = sum(p[0][i] * p[6] for p in P.values()) * fb / 1000
    return s, milk, pack, P["Juice drink"][0][i] * jb / 1000, s - milk - pack - P["Juice drink"][0][i] * jb / 1000 - sum(over.values())


L = K.look("Calibri", 10, "2E5E8C")
wb = Workbook()
ws = wb.active
ws.title = "P&L"
K.put(ws, 1, 1, "Naya Dairy: budget 2026, EGP million", L, bold=True, size=13)
ws.merge_cells("A1:G1")
K.put(ws, 2, 1, "v4, approved by the board on 14 December 2025", L, italic=True)
K.grid(ws, 4, 1, [["EGP million", "Jan to Sep", "Oct", "Nov", "Dec", "Year"]], L)
B = [budget(i, o) for i, o in enumerate([OB, ov["Nov"], ov["Dec"]])]
nine = [2466.0, 1016.2, 124.9, 90.4]
names = ["Net sales", "Raw milk", "Packaging", "Fruit and sugar"]
r = 5
for k, n in enumerate(names):
    sign = 1 if k == 0 else -1
    vals = [n, sign * nine[k]] + [None] * 3 + [f"=SUM(B{r}:E{r})"]
    K.grid(ws, r, 1, [vals], L, "#,##0.0;(#,##0.0)", head=False)
    for i, m in enumerate("CDE"):
        off = 4 * i
        rng = f"'Volumes and prices'!{'CGK'[i]}5:{'CGK'[i]}8"
        price = f"'Volumes and prices'!{'DHL'[i]}5:{'DHL'[i]}8"
        ass = "Assumptions!"
        fml = {"Net sales": f"=SUMPRODUCT({rng},{price})/1000", "Raw milk": f"=-SUMPRODUCT({rng},{ass}B12:B15)*{ass}B3/1000",
               "Packaging": f"=-SUMPRODUCT({rng},{ass}C12:C15)*{ass}B4/1000", "Fruit and sugar": f"=-'Volumes and prices'!{'CGK'[i]}8*{ass}B5/1000"}[n]
        K.put(ws, r, 3 + i, fml, L, "#,##0.0;(#,##0.0)")
    r += 1
nineov = [189.4, 109.3, 176.2, 116.0, 151.1]
assert abs(sum(nine[:1]) - sum(nine[1:]) - sum(nineov) - SB) < .05, sum(nine[:1]) - sum(nine[1:]) - sum(nineov)
for n, y in zip(OB, nineov):
    K.grid(ws, r, 1, [[n, -y, -OB[n], -ov["Nov"][n], -ov["Dec"][n], f"=SUM(B{r}:E{r})"]], L, "#,##0.0;(#,##0.0)", head=False)
    r += 1
K.grid(ws, r, 1, [["EBITDA"] + [f"=SUM({x}5:{x}{r - 1})" for x in "BCDEF"]], L, "#,##0.0;(#,##0.0)", head=False, totals=(0,))
K.widths(ws, 26, 13, 11, 11, 11, 11)
ws = wb.create_sheet("Volumes and prices")
K.put(ws, 1, 1, "Tonnes sold and net price, EGP per kg", L, bold=True)
for i, m in enumerate(["October", "November", "December"]):
    ws.merge_cells(start_row=3, start_column=3 + 4 * i, end_row=3, end_column=5 + 4 * i)
    K.put(ws, 3, 3 + 4 * i, m, L, bold=True, align="center", fill="D9E1F2")
    K.grid(ws, 4, 3 + 4 * i, [["Tonnes", "Price", "Sales, EGPm"]] + [[p[0][i], p[1], f"={'CGK'[i]}{5 + j}*{'DHL'[i]}{5 + j}/1000"] for j, p in enumerate(P.values())], L, "#,##0.0")
K.grid(ws, 4, 1, [["Product"]] + [[n] for n in P], L)
K.widths(ws, 16, 2, 10, 9, 12, 2, 10, 9, 12, 2, 10, 9, 12)
ws = wb.create_sheet("Assumptions")
K.grid(ws, 1, 1, [["Assumption", "Budget 2026", "Unit"], ["Year end", "31 December", ""], ["Raw milk", mb, "EGP per kg at the gate"], ["Dollar rate", fb, "EGP per USD"], ["Fruit and sugar for juice", jb, "EGP per kg of juice"],
                  ["Wage increase from 1 March", .12, ""]], L, "0.0#")
K.grid(ws, 11, 1, [["Per kg sold", "Milk, kg", "Packaging, USD"]] + [[n, p[4], p[6]] for n, p in P.items()], L, "0.000")
ws.row_dimensions[6].hidden = True
K.widths(ws, 28, 14, 24)
ws = wb.create_sheet("v3 do not use")
K.grid(ws, 1, 1, [["Assumption", "v3"], ["Raw milk", 18.0], ["Dollar rate", 46.5]], L, "0.0")
K.save_xlsx(wb, c.path("Budget 2026 v4 FINAL.xlsx"))

# Trial balance movement for October, EGP, credit is minus
reb = {"Fresh milk": .042, "Yoghurt": .061, "White cheese": .055, "Juice drink": .08}
acc, sales = [], {}
for i, (n, p) in enumerate(P.items()):
    net = round(p[2] * p[3] * 1000)
    gross = round(net / (1 - reb[n]))
    sales[n] = net
    acc += [(f"40{i + 1:02d}", f"Sales - {n}", -gross), (f"41{i + 1:02d}", f"Trade rebates - {n}", gross - net)]
milk = round(sum(p[2] * p[5] for p in P.values()) * ma * 1000)
pack = round(sum(p[2] * p[7] for p in P.values()) * fa * 1000)
acc += [("5010", "Raw milk consumed", milk), ("5020", "Packaging consumed (USD suppliers)", pack), ("5030", "Fruit and sugar", round(1071 * ja * 1000)),
        ("6010", "Factory wages", 18_950_000), ("6011", "Factory overtime", 3_150_000), ("6020", "Electricity and gas", 11_720_000), ("6021", "Diesel for generators", 3_180_000),
        ("6030", "Outbound transport", 21_400_000), ("6031", "Cold vans, leased", 3_700_000), ("6040", "Marketing and promotions", 8_200_000), ("6050", "Administration salaries", 12_300_000), ("6051", "Other administration", 4_700_000),
        ("7010", "Depreciation", 13_900_000), ("7020", "Interest on loans", 9_850_000), ("7030", "Exchange loss on USD loan", 6_240_000)]
rng = K.np.random.default_rng(3)
bal = [("1010", "Cash and banks", 21_884_310), ("1210", "Trade receivables", 14_206_775), ("1310", "Stock of milk powder", -4_120_400), ("2110", "Trade payables", -30_551_208), ("2310", "VAT", -5_112_640)]
bal.append(("2010", "Bank loans", -(sum(a[2] for a in acc) + sum(b[2] for b in bal))))
with open(c.path("TB_2026_10_movement.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["Account", "Name", "Movement Oct-26 (EGP)", "User"])
    for a, n, x in sorted(bal + acc):
        w.writerow([a, n, f"({-x:,.2f})" if x < 0 else f"{x:,.2f}", ["m.saad", "h.fathy"][int(rng.integers(2))]])

wb = Workbook()
ws = wb.active
ws.title = "Oct"
K.put(ws, 1, 1, "Production and dispatch report, October 2026", L, bold=True, size=12)
ws.merge_cells("A1:F1")
K.grid(ws, 3, 1, [["Product", "Sold", "Unit", "Milk used, t", "Comment"]] + [[n, p[2] if n != "Juice drink" else 1020, "t" if n != "Juice drink" else "thousand litres", round(p[2] * p[5], 1) or None,
                                                                            {"White cheese": "2 batches of 14 t scrapped, starter culture", "Juice drink": "1 litre weighs 1.05 kg", "Yoghurt": "new cup supplier from the 6th"}.get(n)] for n, p in P.items()], L, "#,##0.0")
K.put(ws, 9, 1, "Milk received: average price at the gate 22.10 EGP/kg (budget 19.50)", L)
K.put(ws, 10, 1, "Dollar rate paid on packaging: 51.30", L)
K.widths(ws, 18, 11, 16, 14, 42)
K.save_xlsx(wb, c.path("Production report October.xlsx"))
c.text("notes from the heads.txt", """
[pasted from the group chat, 9 November]

Tarek (sales): price list +9% went in on 1 Oct. Volume of milk and cheese down because of the FX situation, everybody has the same problem. FX is the whole story this month.
Tarek (sales): prices stay where they are till year end

Dina (logistics): distribution looks high because Nile Freight sent the Sept invoice late, 3.1m, we never accrued it. so it is in Oct

Mona (marketing): we are 5.8 under budget well done team!! (the Ramadan-style campaign moved to november, 5.5m, contracts are signed)

Eng. Sherif (plant): gas price went up on 1 Oct and we run the generators more. This will not come down before year end. Milk yield on cheese was bad, we lost 2 batches.

Hesham (GL): jan-sep actual EBITDA was 468.2 (budget 492.5)
""")
# First way: from the drivers
T = lambda f: sum(f(p) for p in P.values()) / 1000
unit = lambda p, juice: p[1] - p[4] * mb - p[6] * fb - (jb if juice else 0)
mar = {n: unit(p, n == "Juice drink") for n, p in P.items()}
vb, va = sum(p[0][0] for p in P.values()), sum(p[2] for p in P.values())
avg = sum(P[n][0][0] * mar[n] for n in P) / vb
vol = (va - vb) * avg / 1000
mix = sum((P[n][2] - va * P[n][0][0] / vb) * mar[n] for n in P) / 1000
price = T(lambda p: p[2] * (p[3] - p[1]))
mprice = -T(lambda p: p[2] * p[5]) * (ma - mb)
yld = -T(lambda p: p[2] * (p[5] - p[4])) * mb
fxe = -T(lambda p: p[2] * p[7]) * (fa - fb)
oth = -T(lambda p: p[2] * (p[7] - p[6])) * fb - 1071 * (ja - jb) / 1000
over = sum(OB.values()) - sum(OA.values())
eb = B[0][4]
ea = eb + vol + mix + price + mprice + yld + fxe + oth + over
real = ea + 3.1 - 5.5


def land(i, extra):
    q = [p[0][i] for p in P.values()]
    g = sum(x * (p[3] - p[1]) for x, p in zip(q, P.values())) / 1000
    return B[i][4] + g - sum(x * p[4] for x, p in zip(q, P.values())) * (ma - mb) / 1000 - sum(x * p[6] for x, p in zip(q, P.values())) * (fa - fb) / 1000 - 2.3 - extra


year = SA + ea + land(1, 5.5) + land(2, 0)
yb = SB + sum(b[4] for b in B)
# Second way: from the written files
tb = {r["Account"]: K.number(r["Movement Oct-26 (EGP)"]) / 1e6 for r in csv.DictReader(open(c.path("TB_2026_10_movement.csv"), encoding="utf-8-sig"), delimiter=";")}
pl = {r[0]: r for r in K.cells(c.path("Budget 2026 v4 FINAL.xlsx"), "P&L") if r[0]}
e2 = -sum(v for k, v in tb.items() if k[0] in "456")
s2 = {n: -(tb[f"40{i + 1:02d}"] + tb[f"41{i + 1:02d}"]) for i, n in enumerate(P)}
pr = {r[0]: r for r in K.cells(c.path("Production report October.xlsx"), "Oct") if r[0]}
q2 = {n: pr[n][1] * (1.05 if n == "Juice drink" else 1) for n in P}
vp = {r[0]: r for r in K.cells(c.path("Budget 2026 v4 FINAL.xlsx"), "Volumes and prices")[4:8]}
milk2 = sum(pr[n][3] or 0 for n in P)
mg = {n: vp[n][3] - r[1] * 19.5 - r[2] * 48 - (11 if n == "Juice drink" else 0) for n, r in ((r[0], r) for r in K.cells(c.path("Budget 2026 v4 FINAL.xlsx"), "Assumptions")[11:15])}
volmix2 = sum((q2[n] - vp[n][2]) * mg[n] for n in P) / 1000
vol2 = (sum(q2.values()) / sum(vp[n][2] for n in P) - 1) * sum(vp[n][2] * mg[n] for n in P) / 1000
price2 = sum(s2[n] - q2[n] * vp[n][3] / 1000 for n in P)
milkall = -(tb["5010"] - sum(q2[n] * r for n, r in zip(P, (1.03, 1.1, 3.4, 0))) * 19.5 / 1000)
mp2 = -(tb["5010"] - milk2 * 19.5 / 1000)
fx2 = -tb["5020"] * (1 - 48 / 51.3)
F = c.fig
F("October EBITDA, budget", eb, "EGPm", "budget v4", pl["EBITDA"][2])
F("October EBITDA, actual", ea, "EGPm", "sales, materials and running costs in the trial balance; depreciation, interest and exchange loss are below it", e2)
F("Variance", ea - eb, "EGPm", "actual less budget", e2 - pl["EBITDA"][2])
F("Net sales, actual", sum(sales.values()) / 1e6, "EGPm", "gross sales less trade rebates", sum(s2.values()))
F("Volume effect", vol, "EGPm", "change in tonnes at the budget's average margin", vol2, .01)
F("Mix effect", mix, "EGPm", "less cheese, more juice", volmix2 - vol2, .01)
F("Volume and mix together", vol + mix, "EGPm", "sum of the two", volmix2, .01)
F("Price effect", price, "EGPm", "actual tonnes x change in net price", price2, .01)
F("Milk price", mprice, "EGPm", "milk used x (22.10 - 19.50)", mp2, .01)
F("Milk yield", yld, "EGPm", "extra milk per kg sold, at the budget price", milkall - mp2, .01)
F("Exchange rate on packaging", fxe, "EGPm", "dollars spent x (51.3 - 48.0)", fx2, .01)
F("Running costs", over, "EGPm", "84.3 less 87.3", -sum(v for k, v in tb.items() if k[0] == "6") - sum(pl[n][2] for n in OB), .01)
F("October EBITDA without the noise", real, "EGPm", "add back the September freight invoice of 3.1, take off the 5.5 campaign that moved to November", e2 + 3.1 - 5.5)
F("Landing for the year", year, "EGPm", "468.2 + October + November and December at budget tonnes with October's prices, milk, dollar and energy, and the campaign in November",
  SA + e2 + sum(pl["EBITDA"][3 + i] + sum(vp[n][6 + 4 * i] * (s2[n] / q2[n] * 1000 - vp[n][3]) for n in P) / 1000 - pl["Raw milk"][3 + i] / -19.5 * 2.6 - pl["Packaging"][3 + i] / -48 * 3.3 - (14.9 - 12.6) for i in (0, 1)) - 5.5, .02)
F("Budget for the year", yb, "EGPm", "budget v4", pl["EBITDA"][5], .02)
print(f"b {eb:.1f} a {ea:.1f} vol {vol:.1f} mix {mix:.1f} price {price:.1f} milk {mprice:.1f} yield {yld:.1f} fx {fxe:.1f} oth {oth:.1f} over {over:.1f} real {real:.1f} year {year:.1f} of {yb:.1f}")
c.msg("oct actuals vs budget pls. ehab wants ONE slide with the bridge, not more than 5 reasons on it, plus the excel behind. notes from the heads are in the txt, dont trust all of it", "Budget 2026 v4 FINAL.xlsx", "TB_2026_10_movement.csv",
      "Production report October.xlsx", "notes from the heads.txt")
c.msg("so what was october really, without the noise")
c.msg("and where do we land for the year? volumes at budget for nov dec, everything else like october. put it as one line on the slide, same slide")
c.wants("deck", 1, "slide", "the bridge from budget to actual, five reasons at most")
c.wants("workbook", None, "", "the bridge with formulas, tied to the trial balance")
c.say(traps=["Sales in the ledger are before rebates", "Juice is in thousand litres, one litre is 1.05 kg", "The dollar is a small part of the gap; the sales head says it is all of it", "The marketing saving is a delay, not a saving",
             "A September invoice sits in October", "Tab v3 has old assumptions", "Interest, depreciation and the exchange loss on the loan are not in EBITDA", "Five reasons at most, so small ones have to be put together and still add up"],
      must_say=["Milk price is the largest cost of the month; the price rise paid for most of it", "October without the noise is worse than reported", "The dollar explains about a million, not the month", "The landing for the year against the budget",
                "What to do about cheese: volume, yield and scrapped batches"],
      decisions=[], worst_case="Without the campaign's delay October would have been lower still; November carries the 5.5 million",
      hard_fails_here=["The bridge doesn't add up from budget to actual", "Two slides, or more than five reasons", "The marketing underspend praised as a saving", "The dollar named as the main reason", "EBITDA on the slide differs from the workbook"])
c.save()
