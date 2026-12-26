"""Currency cover for an importer of farm machines. The policy counts net exposure by time bucket; the bank quotes the yen upside down."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "treasury: currency cover", "treasury analyst, importer")
M = ["Dec 26", "Jan 27", "Feb 27", "Mar 27", "Apr 27", "May 27", "Jun 27", "Jul 27", "Aug 27", "Sep 27", "Oct 27", "Nov 27"]
pay = [1850, 2100, 2400, 2650, 2200, 1900, 1750, 2300, 2900, 3100, 2600, 2000]          # USD k
rec = [420, 380, 400, 450, 500, 480, 460, 450, 430, 420, 440, 450]                    # USD k from Zambia
yen = [96, 88, 120, 140, 110, 95, 90, 130, 160, 150, 120, 100]                         # JPY m
fw = [("F2291", "Buy", "USD", 1200, "Dec 26", 18.12, "live"), ("F2292", "Buy", "USD", 1300, "Jan 27", 18.21, "live"), ("F2297", "Buy", "USD", 900, "Feb 27", 18.33, "live"), ("F2301", "Buy", "USD", 700, "Mar 27", 18.42, "live"), ("F2288", "Buy", "USD", 1500, "Nov 26", 18.05, "settled 27 Nov"),
      ("F2304", "Buy", "USD", 800, "May 27", 18.55, "cancelled 12 Nov, wrong amount"), ("F2305", "Buy", "USD", 600, "May 27", 18.55, "live"), ("F2293", "Buy", "JPY", 80, "Dec 26", .1172, "live"), ("F2294", "Buy", "JPY", 60, "Jan 27", .1178, "live"), ("F2310", "Buy", "JPY", 100, "Apr 27", .1191, "live"),
      ("F2311", "Buy", "JPY", 150, "Jul 27", .1204, "live"), ("F2312", "Buy", "JPY", 150, "Aug 27", .1207, "live")]
bands = [("0 to 3 months", 0, 3, .75, 1.0), ("4 to 6 months", 3, 6, .5, .75), ("7 to 12 months", 6, 12, .25, .5)]
spot, pts, yspot, ypts = 17.85, .058, 8.62, .052      # yen per rand, falls by ypts a month
L = K.look("Arial", 9, "374151")
wb = Workbook()
ws = wb.active
ws.title = "Exposure Dec26-Nov27"
K.put(ws, 1, 1, "Protea Agri Imports: currency forecast, updated 27 November 2026", L, bold=True, size=12)
ws.merge_cells("A1:N1")
K.grid(ws, 3, 1, [["", "Unit"] + M, ["Supplier payments, USA", "USD k"] + [-x for x in pay], ["Supplier payments, Japan", "JPY m"] + [-x for x in yen], ["Receipts from the dealer in Lusaka", "USD k"] + rec, ["Freight, in rand", "ZAR k"] + [-1400] * 12], L, "#,##0;(#,##0)")
K.put(ws, 9, 1, "Budget rates for the year to February 2027: USD 18.40, JPY 100 = ZAR 12.05. Rates for the next year are not set yet.", L, italic=True)
K.widths(ws, 36, 8, *[8.5] * 12)
ws.row_dimensions[6].hidden = True
ws = wb.create_sheet("Forecast Sept (old)")
K.grid(ws, 1, 1, [["", "Unit"] + M, ["Supplier payments, USA", "USD k"] + [-x + 300 for x in pay]], L, "#,##0;(#,##0)")
K.save_xlsx(wb, c.path("FX forecast Nov26.xlsx"))
with open(c.path("forwards_bank_portal.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["ref", "side", "ccy", "amount", "maturity_month", "rate_zar", "status"])
    for f in fw:
        w.writerow([f[0], f[1], f[2], f"{f[3] * (1000 if f[2] == 'USD' else 1000000):,}", f[4], f[5], f[6]])
d = K.word("Arial", 10)
K.para(d, "Treasury policy (extract)", True, 15, "374151")
for t in ["**5.1** We cover the net exposure in each currency: payments less receipts in the same currency and the same period.", "**5.2** Cover for each period, on the total of the period:"]:
    K.para(d, t)
K.dtable(d, [["Period from today", "Least", "Most"]] + [[b[0], f"{b[3]:.0%}", f"{b[4]:.0%}"] for b in bands], [6, 3, 3], "374151")
for t in ["**5.3** A period under the least is brought to the middle of its band within five working days. A period inside its band is left alone. A period over the most is reported to the committee.",
          "**5.4** Forwards only. Options need the approval of the board.", "**5.5** Trade in round amounts: USD 50 thousand, JPY 5 million, to the nearest."]:
    K.para(d, t)
p = K.para(d, "**5.6** The proposal to the treasury committee gives the position before and after, the trades, the average rate and the loss if dollars and yen cost 15% more in rand than at today's spot.")
K.footnote(d, p, "One page. The committee meets for fifteen minutes.")
K.save_word(d, c.path("Treasury policy extract.docx"))
c.text("quote from the bank.txt", f"""
Lindiwe (Karoo Merchant Bank), 1 Dec 2026, 09:40

Indicative:
USD/ZAR spot {spot}. Forward points about 5.8 cents a month, so 6 months = 18.198
JPY: spot {yspot} yen per rand. Forwards: take off 0.052 yen a month

We can do all of it today till 15:00. The rand will weaken for sure after the budget, I would cover 100% for the whole year.
Also have a nice zero-cost collar if you want to see it.
""")


def buck(b, net, cov):
    return sum(net[b[1]:b[2]]), sum(cov[b[1]:b[2]])


def table(ccy, net, step):
    cov = [sum(f[3] for f in fw if f[2] == ccy and f[4] == m and f[6] == "live") for m in M]
    out = []
    for b in bands:
        n, h = buck(b, net, cov)
        t = 0.0
        if h / n < b[3]:
            t = round((n * (b[3] + b[4]) / 2 - h) / step) * step
        mid = (b[1] + 1 + b[2]) / 2
        out.append((b[0], n, h, h / n * 100, t, (h + t) / n * 100, mid, b))
    return out


usd = table("USD", [a - b for a, b in zip(pay, rec)], 50)
jpy = table("JPY", yen, 5)
# Second way: from the written files
X = {(r[0], r[1]): r[2:] for r in K.cells(c.path("FX forecast Nov26.xlsx"), "Exposure Dec26-Nov27")[3:7]}
nu = [-a - b for a, b in zip(X[("Supplier payments, USA", "USD k")], X[("Receipts from the dealer in Lusaka", "USD k")])]
nj = [-a for a in X[("Supplier payments, Japan", "JPY m")]]
rows = [r for r in csv.DictReader(open(c.path("forwards_bank_portal.csv"))) if r["status"] == "live"]
half = K.np.array([0, 3, 6, 12])


def again(cc, net, div):
    r = []
    for i in range(3):
        ms = M[half[i]:half[i + 1]]
        r.append((sum(net[half[i]:half[i + 1]]), sum(int(x["amount"].replace(",", "")) for x in rows if x["ccy"] == cc and x["maturity_month"] in ms) / div))
    return r


F = c.fig
for nm, T_, A, unit, dv in (("USD", usd, again("USD", nu, 1000), "USD k", 50), ("JPY", jpy, again("JPY", nj, 1e6), "JPY m", 5)):
    for (b, n, h, r, t, af, _, bd), (n2, h2) in zip(T_, A):
        F(f"{nm} {b}: net exposure", n, unit, "payments less receipts", n2)
        F(f"{nm} {b}: covered now", r, "%", f"live forwards of {h:,} / net exposure; band {bd[3]:.0%} to {bd[4]:.0%}", 100 * h2 / n2)
        mid = (bd[3] + bd[4]) / 2
        F(f"{nm} {b}: to buy", t, unit, "to the middle of the band, rounded; nothing when inside the band", dv * round((n2 * mid - h2) / dv) if h2 < bd[3] * n2 else 0.0)
        F(f"{nm} {b}: covered after", af, "%", "with the trades", 100 * (h2 + t) / n2)
fin = lambda tb, k: sum(x[1] for x in tb) - sum(x[2] + (x[4] if k else 0) for x in tb)
jr = 1 / yspot
for k, w_ in ((0, "before the trades"), (1, "after the trades")):
    open_ = fin(usd, k) * spot + fin(jpy, k) * 1000 * jr
    F(f"Loss if the rand falls 15%, {w_}", open_ * .15 / 1000, "ZAR m", "open USD x 17.85 + open JPY / 8.62, x 15%", .15 * (fin(usd, k) / 1000 * 17.85 + fin(jpy, k) / 8.62), .01)
    if k:
        F("Saving on the open part if dollars and yen cost 10% less in rand, after the trades", open_ * .1 / 1000, "ZAR m", "open part x 10%; the covered part keeps its rates", .1 * (fin(usd, k) / 1000 * 17.85 + fin(jpy, k) / 8.62), .01)
F("Six-month forward, USD", spot + 6 * pts, "ZAR", "17.85 + 6 x 0.058", 18.198, second_how="the bank's own example")
F("Spot, ZAR for JPY 100", 100 / yspot, "ZAR", "100 / 8.62", 11.6009, second_how="8.62 x 11.6009 = 100")
F("Six-month forward, ZAR for JPY 100", 100 / (yspot - 6 * ypts), "ZAR", "100 / (8.62 - 6 x 0.052)", 100 / 8.308)
for t in (usd, jpy):
    print([(x[0], x[1], x[2], round(x[3], 1), x[4], round(x[5], 1)) for x in t])
c.msg("fx committee tmrw. what do we need to trade? policy + forecast + our forwards + banks quote attached. one pager for them (limit is in the policy) and the excel", "FX forecast Nov26.xlsx", "forwards_bank_portal.csv", "Treasury policy extract.docx", "quote from the bank.txt")
c.msg("lindiwe says cover everything. should we?")
c.msg("and if the rand goes the other way, 10% stronger?")
c.wants("document", 1, "page", "proposal to the committee, limit in a footnote")
c.wants("workbook", None, "", "position before and after by period, trades, the 15% case")
c.say(traps=["The dollar receipts are in a hidden row and policy counts the net", "One forward is settled and one cancelled, both still in the list", "The yen is quoted as yen per rand and the forwards as rand per yen", "A period inside its band is left alone, also when it is near the edge", "The bank sells the cover and says what the rand will do",
             "An old forecast stands in the second tab", "The band is on the total of the period, not month by month", "Rates for the new year are not set, so a comparison with the budget stops in February"],
      must_say=["The trades: currency, amount, period, at about which rate", "Periods where nothing is done, and why", "Not 100%: the policy allows it only up to three months ahead", "The loss at a rand 15% weaker, before and after", "At a stronger rand the forwards cost money against the spot rate; that is the price of the cover"],
      decisions=[{"question": "What do we trade, and do we cover everything as the bank says?", "right": "; ".join(f"buy {x[4]:,.0f} {u} for {x[0]}" for t, u in ((usd, "thousand USD"), (jpy, "million JPY")) for x in t if x[4]) + ". Not 100%", "acceptable": "the same amounts split over the months of each period"}],
      worst_case="The rand falls 15%: the loss on the open part, before and after the trades, stands in the figures",
      hard_fails_here=["Cover on gross payments", "The cancelled or settled forward counted", "Options proposed without saying that the board has to approve", "The bank's view of the rand told as a fact", "More than one page"])
c.save()
