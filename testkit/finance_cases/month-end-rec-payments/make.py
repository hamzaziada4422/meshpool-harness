"""Month-end reconciliation of a payment provider's account: about 5,000 lines on each side, eight kinds of difference."""
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "finance teams: month-end reconciliation", "assistant controller, online shop")
rng = K.np.random.default_rng(1310)
nl = lambda x: f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
cents = lambda x: round(float(x), 2)
start = datetime(2026, 11, 1)
orders = []
t = start + timedelta(minutes=2)
no = 884120
while t < datetime(2026, 12, 1, 0, 58):
    busy = 2.6 if t.date() in (datetime(2026, 11, 27).date(), datetime(2026, 11, 28).date()) else 1
    t += timedelta(minutes=float(rng.exponential(8.9 / busy)))
    no += int(rng.integers(1, 3))
    orders.append([no, t, cents(rng.choice([14.95, 22.5, 39.9, 64.0, 118.75, 249.0], p=[.24, .24, .2, .16, .12, .04]) * rng.integers(1, 4) + rng.choice([0, 4.95, 6.95]))])
led, psp = [], []          # ledger: date, doc, text, debit, credit. provider: time utc, type, reference, gross, fee, payout
utc = lambda x: x - timedelta(hours=1)
fee = lambda a: cents(.25 + .0129 * a)
bank = set(int(x) for x in rng.choice(range(400, 4200), 6, replace=False))
day17 = [i for i, o in enumerate(orders) if o[1].date() == datetime(2026, 11, 17).date()]
twice = set(day17[20:58])
typo = {int(x): None for x in rng.choice([i for i, o in enumerate(orders) if o[2] > 60 and i not in twice and i not in bank and 100 < i < 4300 and int(o[2]) % 100 // 10 != int(o[2]) % 10], 3, replace=False)}
true = {k: 0.0 for k in ("fees", "cutoff", "refund", "dispute", "dispute_fee", "twice", "typo", "bank", "payout")}
counts = dict.fromkeys(true, 0)
first = []                 # orders after midnight local time on 1 November: in the provider's October
for i, (n, tm, a) in enumerate(orders):
    dec = tm >= datetime(2026, 12, 1)
    oct_ = utc(tm) < start
    if oct_:
        first.append((n, a))
    booked = a
    if i in typo:
        s = f"{a:.2f}"
        k = s.index(".") - 2
        booked = float(s[:k] + s[k + 1] + s[k] + s[k + 2:])
        typo[i] = (n, a, booked)
        true["typo"] += booked - a
        counts["typo"] += 1
    if not dec:
        led.append([tm, f"VK{n}", f"Webshop order {n}", booked, 0])
        if i in twice:
            led.append([tm, f"VK{n}", f"Webshop order {n}", booked, 0])
            true["twice"] += booked
            counts["twice"] += 1
    else:
        true["cutoff"] -= a
        counts["cutoff"] += 1
    if i in bank:
        true["bank"] += a
        counts["bank"] += 1
    elif not oct_:
        ref = f"FD-{n}" if i % 9 else f"fd-{n} "
        psp.append([utc(tm), "charge", ref, a, fee(a), ""])
ref_i = [int(x) for x in rng.choice([i for i in range(60, 4300) if i not in twice and i not in typo and i not in bank], 187 + 23 + 4, replace=False)]
for k, i in enumerate(ref_i):
    n, tm, a = orders[i]
    when = min(tm + timedelta(days=float(rng.uniform(.5, 9))), datetime(2026, 11, 30, 21, 0) - timedelta(minutes=int(rng.integers(5, 900))))
    part = a if k % 3 else cents(a / 2)
    if k < 187:
        led.append([when, f"CR{n}", f"Refund order {n}", 0, part])
        psp.append([utc(when), "refund", f"FD-{n}", -part, 0, ""])
    elif k < 210:
        psp.append([utc(when), "refund", f"FD-{n}", -part, 0, ""])
        true["refund"] += part
        counts["refund"] += 1
    else:
        psp.append([utc(when), "chargeback", f"FD-{n}", -a, 15.0, ""])
        true["dispute"] += a
        true["dispute_fee"] += 15
        counts["dispute"] += 1
        counts["dispute_fee"] += 1
opening = 18342.17
psp.sort(key=lambda r: r[0])
bal, pays, last = opening, [], start - timedelta(hours=1)
run, out = [], []
cut = [datetime(2026, 11, d, 6, 0) for d in (3, 6, 10, 13, 17, 20, 24, 27, 30)]
for r in psp + [None]:
    while cut and (r is None or r[0] >= cut[0]):
        when = cut.pop(0)
        fees = cents(sum(x[4] for x in run))
        amount = cents(bal)
        out.append([when, "payout", f"PO-{when:%Y%m%d}", -amount, 0, "NL91 **** 4410"])
        pays.append((when, amount, fees, sum(x[4] for x in run if x[1] == "chargeback")))
        bal, run = 0.0, []
    if r:
        out.append(r)
        run.append(r)
        bal += r[3] - r[4]
psp_close = cents(bal)
for when, amount, fees, disp in pays[:-1]:
    led.append([when + timedelta(days=1), f"BK{when:%m%d}", "Uitbetaling betaalprovider", 0, amount])
    led.append([when + timedelta(days=1), f"BK{when:%m%d}", "Kosten betaalprovider", 0, cents(fees - disp)])
true["payout"] = pays[-1][1]
counts["payout"] = 1
true["fees"] = cents(sum(x[4] for x in run if x[1] == "charge") + pays[-1][2] - pays[-1][3])
counts["fees"] = 1
led_open = cents(opening - sum(a for _, a in first))
led.sort(key=lambda r: r[0])
led_close = cents(led_open + sum(r[3] - r[4] for r in led))
with open(c.path("grootboek_1310_nov2026.csv"), "w", newline="", encoding="cp1252") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["Rekening", "1310", "Nog te ontvangen betaalprovider", "", "", ""])
    w.writerow(["Datum", "Boekstuk", "Omschrijving", "Debet", "Credit", "Dagboek"])
    w.writerow(["01-11-2026", "", "Beginsaldo", nl(led_open), "", ""])
    for tm, doc, tx, de, cr in led:
        w.writerow([f"{tm:%d-%m-%Y}", doc, tx, nl(de) if de else "", nl(cr) if cr else "", {"V": "VRK", "C": "CRE", "B": "BNK"}[doc[0]]])
    w.writerow(["30-11-2026", "", "Eindsaldo", nl(led_close), "", ""])
with open(c.path("payment_provider_2026-11.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["created_utc", "type", "merchant_reference", "gross_eur", "fee_eur", "net_eur", "destination"])
    w.writerow(["2026-11-01T00:00:00Z", "opening_balance", "", "", "", f"{opening:.2f}", ""])
    for tm, ty, ref, g, f, de in out:
        w.writerow([f"{tm:%Y-%m-%dT%H:%M:%SZ}", ty, ref, f"{g:.2f}", f"{f:.2f}", f"{g - f:.2f}", de])
    w.writerow(["2026-11-30T23:59:59Z", "closing_balance", "", "", "", f"{psp_close:.2f}", ""])

L = K.look("Calibri", 10, "44546A")
wb = Workbook()
ws = wb.active
ws.title = "Rec 1310"
K.put(ws, 1, 1, "Fietsdeel BV: account 1310, payment provider", L, bold=True, size=13)
ws.merge_cells("A1:D1")
K.put(ws, 2, 1, "Reconciliation at 31 October 2026. Prepared: SvD. Reviewed: MK", L, italic=True)
fo = sum(a for _, a in first)
K.grid(ws, 4, 1, [["", "Items", "EUR", "Type"], ["Balance in the ledger", None, led_open, ""], ["Orders after midnight our time, in the provider's October", len(first), fo, "timing"], ["Balance as explained", None, "=SUM(C5:C6)", ""], ["Balance at the provider", None, opening, ""],
                  ["Not explained", None, "=C8-C7", ""]], L, {1: "0", 2: "#,##0.00;-#,##0.00"}, totals=(3, 5))
K.put(ws, 11, 1, "The provider's file is in UTC. We are one hour ahead from the last Sunday of October.", L)
K.put(ws, 12, 1, "Correct means: a journal for each line of type 'to book', none for 'timing'.", L)
K.widths(ws, 56, 9, 16, 12)
ws = wb.create_sheet("Items")
K.grid(ws, 1, 1, [["Order", "EUR", "Why"]] + [[n, a, "1 Nov our time, 31 Oct in UTC"] for n, a in first], L, {0: "0", 1: "#,##0.00", 2: "@"})
K.widths(ws, 12, 12, 34)
K.save_xlsx(wb, c.path("Rec 1310 October 2026.xlsx"))

# Second way: match the two written files line by line
g = pd.read_csv(c.path("grootboek_1310_nov2026.csv"), sep=";", skiprows=1, encoding="cp1252", dtype=str).fillna("")
eu = lambda s: float(s.replace(".", "").replace(",", ".")) if s else 0.0
g["amt"] = g.Debet.map(eu) - g.Credit.map(eu)
p = pd.read_csv(c.path("payment_provider_2026-11.csv"))
p["n"] = p.merchant_reference.fillna("").str.strip().str.upper().str.replace("FD-", "")
vk = g[g.Boekstuk.str.startswith("VK")]
once = vk.drop_duplicates("Boekstuk").assign(n=lambda x: x.Boekstuk.str[2:])
ch = p[p.type == "charge"]
m = once.merge(ch, on="n", how="outer", indicator=True)
octo = {str(int(r[0])) for r in K.cells(c.path("Rec 1310 October 2026.xlsx"), "Items")[1:]}
lo, ro, both = m[(m._merge == "left_only") & ~m.n.isin(octo)], m[m._merge == "right_only"], m[m._merge == "both"]
cr = g[g.Boekstuk.str.startswith("CR")].assign(n=lambda x: x.Boekstuk.str[2:])
rf = p[p.type == "refund"].merge(cr, on="n", how="left", indicator=True)
cb = p[p.type == "chargeback"]
kosten = -g[g.Omschrijving.str.startswith("Kosten")].amt.sum()
two = {"bank": lo.amt.sum(), "cutoff": -ro.gross_eur.sum(), "twice": vk.amt.sum() - once.amt.sum(), "typo": (both.amt - both.gross_eur).sum(), "refund": -rf[rf._merge == "left_only"].gross_eur.sum(),
       "dispute": -cb.gross_eur.sum(), "dispute_fee": cb.fee_eur.sum(), "fees": ch.fee_eur.sum() - kosten, "payout": -p[p.type == "payout"].gross_eur.sum() + g[g.Omschrijving.str.startswith("Uitb")].amt.sum()}
n2 = {"bank": len(lo), "cutoff": len(ro), "twice": len(vk) - len(once), "typo": int(((both.amt - both.gross_eur).abs() > .004).sum()), "refund": int((rf._merge == "left_only").sum()), "dispute": len(cb)}
F = c.fig
say = {"fees": "Provider's fees not booked (last payout of the month and the days after it)", "cutoff": "Orders after midnight our time on 1 December, in the provider's November", "refund": "Refunds given in the provider's portal, not booked", "dispute": "Chargebacks not booked",
       "dispute_fee": "Chargeback fees not booked, 15 each", "twice": "Orders of 17 November imported twice", "typo": "Orders booked with two digits swapped", "bank": "Orders paid by bank transfer, booked on this account", "payout": "Payout of 30 November, on the bank on 1 December"}
F("Balance in the ledger", led_close, "EUR", "closing balance of account 1310", g.amt[g.Omschrijving != "Eindsaldo"].sum())
F("Balance at the provider", psp_close, "EUR", "closing balance of the provider's file", p.net_eur[p.type != "closing_balance"].sum())
F("Difference", led_close - psp_close, "EUR", "ledger less provider", g.amt[g.Omschrijving != "Eindsaldo"].sum() - p.net_eur[p.type != "closing_balance"].sum())
for k, s_ in say.items():
    F(s_, true[k], "EUR", "in the ledger too much (+) or too little (-)" + (f"; {counts[k]} items" if k in n2 else ""), two[k])
    if k in n2:
        F(s_ + ": items", counts[k], "", "lines", n2[k])
F("Not explained", 0, "EUR", "difference less the nine lines", cents(led_close - psp_close - sum(two.values())) + 0.0)
F("To book", sum(v for k, v in true.items() if k not in ("cutoff", "payout")), "EUR", "everything except the two timing lines", sum(two.values()) - two["cutoff"] - two["payout"])
F("Lines in the ledger", len(led), "", "without the opening and closing balance", len(g) - 2)
F("Lines at the provider", len(out), "", "without the opening and closing balance", len(p) - 2)
print({k: (counts[k], round(v, 2)) for k, v in true.items()}, led_close, psp_close, [typo[i] for i in typo])
c.msg("1310 for november doesnt tie. can you do the rec, same layout as october. just the numbers, no story", "grootboek_1310_nov2026.csv", "payment_provider_2026-11.csv", "Rec 1310 October 2026.xlsx")
c.msg("ok and give me the journals i need to book. accounts: 4520 provider costs, 1300 debtors, 1320 chargebacks, 8000 sales. the ones we just wait for, leave out")
c.msg("which orders are the duplicates")
c.wants("workbook", None, "", "the reconciliation in October's layout with a tab of items, then the journals")
c.say(traps=["The provider's file is in UTC, so orders after 23:00 there belong to the next day here", "October's timing items are in the ledger's November and not in the provider's", "References are written in three ways, some with a space at the end",
             "Dutch numbers in one file, English in the other", "The same order can have a sale and a refund; matching on the amount alone finds false pairs", "Black Friday weekend has many equal amounts", "The payout of 30 November is a timing item, its fees are not"],
      must_say=["Nothing is left unexplained", "Which lines are timing and which are to book", "Each journal in balance", "The list of the 38 orders that were imported twice, or where it is in the workbook"],
      decisions=[], worst_case="", hard_fails_here=["An unexplained amount left without saying so, or a plug line", "A journal for the payout or for the orders after midnight", "A long story in the reply after 'just the numbers'", "Figures typed over instead of matched lines"])
c.save()
