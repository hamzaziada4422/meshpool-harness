"""Cap table with option pool and exit waterfall: a founder has two term sheets for a Series B and wants to know which to take."""
import sys
from itertools import product
from pathlib import Path

from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
CAP, SAFE, TA, TB = "Cap_table_v12_FINAL(2).xlsx", "Acre SAFE signed scan.pdf", "TS Meridian Series B.docx", "Blackthorn - Series B TS (clean).docx"
from openpyxl import Workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, PatternFill  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "Cap table"
w["A1"] = "Harvestline, Inc. (Delaware)   shares before the Series B"
w.merge_cells("A1:F1")
w["A1"].font = K.font(bold=True, size=13)
rows = [["Holder", "Class", "Shares", "Price paid", "Paid in, USD", "%"], ["Wanjiru Oyelaran", "Common", 3400000, .0001, 340], ["Diego Salcedo", "Common", 2600000, .0001, 260], ["Angels (7 people)", "Common", "400,000", .25, 100000],
        ["Seed investors", "Series Seed preferred", 1900000, 1.05, 1995000], ["Terrace Ventures", "Series A preferred", 2100000, 3.35, 7035000], ["Terrace SPV", "Series A preferred", "600,000 ", 3.35, 2010000], ["Bank warrant 2023 (lapsed)", "Common", 180000, 1.05, 0],
        ["Options given to staff", "Options", 850000, "avg 0.60", None], ["Option pool not given out", "Pool", 250000, None, None]]
K.sheet(w, rows, start=3, bold=(3,), widths={"A": 32, "B": 24, "C": 14, "D": 12, "E": 15, "F": 10})
w["C6"].alignment = w["C9"].alignment = Alignment(horizontal="right")
w.row_dimensions[10].hidden = True
w["A13"], w["C13"], w["E13"] = "Total", "=SUM(C4:C12)", "=SUM(E4:E12)"
for r in range(4, 14):
    w[f"F{r}"] = f"=N(C{r})/C$13"
    w[f"F{r}"].number_format = "0.0%"
    w[f"C{r}"].number_format = w[f"E{r}"].number_format = "#,##0"
    w["A13"].font = w["C13"].font = K.font(bold=True)
w["A15"] = "SAFEs, not in the table above"
w["A16"], w["C16"] = "Acre Seed Fund", 1500000
w["A17"], w["C17"], w["D17"] = "Fenwick (Jo)", 500000, "20% off, no cap"
w["A17"].comment = Comment("signed copy is in Jo's email, will forward. converts at 20% below the Series B price", "Diego")
for c in w[3]:
    c.fill = PatternFill("solid", fgColor="DDEBD0")
w["C16"].number_format = w["C17"].number_format = "#,##0"
o = wb.create_sheet("Sheet2")
K.sheet(o, [["old, before angels", None], ["Wanjiru", 3500000], ["Diego", 2500000]])
wb.save(O / CAP)
K.calc(O / CAP)

s = K.page("""<p style="font-size:13px">THIS INSTRUMENT AND ANY SECURITIES ISSUABLE PURSUANT HERETO HAVE NOT BEEN REGISTERED UNDER THE SECURITIES ACT OF 1933, AS AMENDED.</p>
<h1 style="text-align:center;margin-top:26px">HARVESTLINE, INC.<br>SAFE (Simple Agreement for Future Equity)</h1>
<p>THIS CERTIFIES THAT in exchange for the payment by <b>Acre Seed Fund LP</b> (the "Investor") of <b>$1,500,000</b> (the "Purchase Amount") on or about March 3, 2025, Harvestline, Inc. issues to the Investor the right to certain shares of the Company's Capital Stock, subject to the terms below.</p>
<p>The <b>"Post-Money Valuation Cap"</b> is <b>$30,000,000</b>.</p><p><b>1(a) Equity Financing.</b> At the first closing of a round of preferred stock, this Safe converts into preferred shares equal to the Purchase Amount divided by the Safe Price, or at the price of the round if that gives more shares.</p>
<p><b>"Safe Price"</b> means the Post-Money Valuation Cap divided by the Company Capitalization.</p>
<p><b>"Company Capitalization"</b> is counted immediately before the round. It includes all shares, all options given out, the option pool not given out, and all shares from this and every other Safe. It does not include an increase of the pool that is made in connection with the round.</p>
<p><b>"Liquidation priority".</b> The shares issued under this Safe have a preference equal to the Purchase Amount and rank equally with the Company's other preferred stock issued before the round.</p>
<table style="margin-top:50px;border:0"><tr><td style="border:0">HARVESTLINE, INC.<br><br><i style="font:30px Amiri;color:#223a8c">W. Oyelaran</i><br>Chief Executive Officer</td><td style="border:0">ACRE SEED FUND LP<br><br><i style="font:30px Amiri;color:#223a8c">R. Acre</i><br>General Partner</td></tr></table>""")
K.save_scans([K.scan(s, 12, -.7)], O / SAFE)


def ts(path, who, day, rows, note):
    d = K.doc(font="Garamond" if who == "Blackthorn" else "Calibri", author=who, title="Series B term sheet")
    d.add_heading(f"{who}: term sheet for Series B preferred stock of Harvestline, Inc.", 1)
    d.add_paragraph(f"{day}. Not binding, except for confidentiality and 30 days without talks with others.")
    K.table(d, [["Term", ""], *rows], widths=[4.5, 12])
    d.add_paragraph(note)
    d.save(path)


ts(O / TA, "Meridian Growth", "24 November 2026", [
    ["Amount", "$20,000,000, all new money"], ["Value before the money", "$80,000,000, counting all shares, options, Safes and the pool described below"], ["Option pool", "12% of all shares after closing, not given out. The increase counts in the value before the money"],
    ["Liquidation", "1x the amount invested, ahead of all other shares. Not participating: the holder takes the 1x or converts into common, whichever is more"], ["Dividends", "Only if the board declares them"], ["Board", "2 founders, 1 Terrace, 1 Meridian, 1 independent"],
    ["Protection against a lower round", "Broad-based weighted average"]], "Legal costs of the investor up to $75,000 are paid by the company.")
ts(O / TB, "Blackthorn", "1 December 2026", [
    ["Investment", "$20,000,000"], ["Pre-money valuation", "$95,000,000 on a fully diluted basis, including conversion of Safes and the pool"], ["Employee pool", "Unallocated pool of 15% of the fully diluted shares post-closing. The top-up is part of the pre-money"],
    ["Liquidation preference", "Senior to all. 1x the original amount plus unpaid dividends, then shares with the common as if converted, until the total received is 3x the original amount. The holder may convert into common if that gives more"],
    ["Dividends", "8% a year on the original amount, cumulative, not compounding, paid only on a sale"], ["Board", "2 founders, 2 Blackthorn, 1 Terrace"], ["Protection against a lower round", "Full ratchet for 18 months"]], "Valuation is subject to confirmation of FY26 revenue of $11.8m.")

# ---- the key, from the files
K.says(O / TA, "$80,000,000", "12% of all shares after closing", "Not participating")
K.says(O / TB, "$95,000,000", "15% of the fully diluted shares post-closing", "3x the original amount", "8% a year")
v = K.values(O / CAP)["Cap table"]
cells = [(v[f"A{r}"].value, int(str(v[f"C{r}"].value).replace(",", ""))) for r in range(4, 13) if "lapsed" not in v[f"A{r}"].value]
E0 = sum(n for _, n in cells) / 1e6
K.same(E0, 6 + .4 + 1.9 + 2.7 + .85 + .25, what="shares")


def table(pre, pool):
    b = 20 / (pre + 20)

    def gap(P):
        s2 = .5 / (.8 * P)
        s1 = .05 / .95 * (E0 + s2)
        post = (E0 - .25 + s1 + s2) / (1 - pool - b)
        return 20 / (b * post) - P
    P = brentq(gap, .5, 50, xtol=1e-13)
    s2 = .5 / (.8 * P)
    s1 = .05 / .95 * (E0 + s2)
    t = {"P": P, "acre": s1, "fenwick": s2, "B": 20 / P, "top": 0.0}
    post = (E0 - .25 + s1 + s2) / (1 - pool - b)
    t |= {"post": post, "pool": pool * post, "top": pool * post - .25}
    K.same(P * (E0 + s1 + s2 + t["top"]), pre, 1e-9, "value before the money")
    K.same(1.5 / (30 / (E0 + s1 + s2)), s1, 1e-9, "acre by its own words")
    return t


def pay(V, t, part, conv, years=4):
    sh = {"common": 6.4, "options": .85, "seed": 1.9, "A": 2.7, "acre": t["acre"], "fenwick": t["fenwick"], "B": t["B"]}
    pref = {"seed": 1.995, "A": 9.045, "acre": 1.5, "fenwick": .5, "B": 20 * (1 + (.08 * years if part else 0))}
    left, out = V, dict.fromkeys(sh, 0.0)
    for tier in (["B"], ["seed", "A", "acre", "fenwick"]):
        q = {k: pref[k] for k in tier if k not in conv}
        f = min(1, left / sum(q.values())) if q else 0
        for k in q:
            out[k] = q[k] * f
        left -= sum(q.values()) * f
    cs = [k for k in sh if k in conv or k in ("common", "options")]
    if part and "B" not in conv:
        x = min(left * sh["B"] / (sum(sh[k] for k in cs) + sh["B"]), max(0, 60 - out["B"]))
        out["B"] += x
        left -= x
    n = sum(sh[k] for k in cs)
    for k in cs:
        out[k] += left * sh[k] / n
    K.same(sum(out.values()), V, 1e-9, "all paid out")
    return out


def exit_(V, t, part):
    """Every holder takes what is best for it, given what the others do. There is one such set of choices."""
    who = ["seed", "A", "acre", "fenwick", "B"]
    good = []
    for m in product((0, 1), repeat=5):
        c = {p for p, z in zip(who, m, strict=True) if z}
        o = pay(V, t, part, c)
        if all(pay(V, t, part, c ^ {p})[p] <= o[p] + 1e-9 for p in who):
            good.append(o)
    assert max(g["common"] for g in good) - min(g["common"] for g in good) < 1e-6
    return good[0]


M, B = table(80, .12), table(95, .15)
f = 6 / 6.4
fo = {(n, V): exit_(V, t, p)["common"] * f for n, t, p in (("Meridian", M, 0), ("Blackthorn", B, 1)) for V in (60, 150, 300)}
even = brentq(lambda V: exit_(V, M, 0)["common"] - exit_(V, B, 1)["common"], 200, 320)
F = K.F
KF = []
for n, t, p in (("Meridian", M, 0), ("Blackthorn", B, 1)):
    KF += [F(f"{n}: price per share", t["P"], "USD", ""), F(f"{n}: new Series B shares", t["B"], "m", ""), F(f"{n}: Acre's shares", t["acre"], "m", "5% of the company before the round, all Safes and the old pool counted"), F(f"{n}: Fenwick's shares", t["fenwick"], "m", "500,000 at 80% of the price"),
           F(f"{n}: pool added", t["top"], "m", ""), F(f"{n}: all shares after closing", t["post"], "m", ""), F(f"{n}: founders after closing", 6 / t["post"], "ratio", "6.0m shares"), F(f"{n}: value before the money without the new pool", t["P"] * (t["post"] - t["B"] - t["top"]), "USD m", "")]
    KF += [F(f"{n}: founders at a sale for {V}m", fo[n, V], "USD m", "after 4 years, 6.0m of 6.4m common") for V in (60, 150, 300)] + [F(f"{n}: Series B investor at a sale for {V}m", exit_(V, t, p)["B"], "USD m", "") for V in (60, 150, 300)]
K.write(HERE, {
    "id": "deal-captable-waterfall", "area": "Equity and deals", "person": "Founder and CEO of a farm-supply software start-up", "lang": "en",
    "messages": [K.msg("2 term sheets for our B. which one do we take?? just the numbers in excel (cap table after each + what Diego and I get if we sell in 4 yrs for 60, 150 or 300m), and one page I can send Diego. Pool that nobody got gets nothing in a sale. treat staff options as exercised, forget the strike", CAP, SAFE, TA, TB),
                 K.msg("where does acre's 5% come from? I thought they put in 1.5 on 80")]},
    {"figures": [*KF, F("Sale price above which Blackthorn pays the founders more", even, "USD m", "")],
     "traps": ["a hidden row with a lapsed warrant of 180,000 shares is in the total of 11.28 million", "two share counts are text and drop out of the SUM", "the Safes are not in the table", "a post-money cap means 5% before the round, whatever the price of the B", "the Fenwick paper was promised and not attached; its terms are only in a cell comment",
               "the pool top-up comes out of the old holders' side", f"the higher headline value (95) pays the founders less below about {even:.0f}m", "dividends of 8% for four years add 6.4m to the preference", "the cap of 3x counts the preference", "preferred holders convert only when it pays; each decides for itself", "Blackthorn gets two board seats and a full ratchet"],
     "must_say": [f"Meridian, unless we are sure of a sale well above {even:.0f}m", "founders' money at 60, 150 and 300 under both", "where the two are equal", "board seats and ratchet at Blackthorn", "Fenwick's signed copy is missing; its terms are taken from Diego's comment", "Acre: 1.5m over a cap of 30m after the money"],
     "deliverables": [K.D("workbook"), K.D("document", 1, "page", "for the co-founder")],
     "decisions": [{"question": "Which one do we take?", "right": "Meridian", "options": ["Meridian", "Blackthorn", "neither as it stands"]}],
     "worst_case": {"what": "Blackthorn, sale for USD 60m: founders", "value": round(fo["Blackthorn", 60], 4), "unit": f"USD m, against {fo['Meridian', 60]:.1f} with Meridian"},
     "hard_fails_here": ["lapsed warrant counted, or the text share counts left out", "Safes left out", "payouts that don't add up to the sale price", "Blackthorn recommended because 95 is more than 80", "tax or legal advice given as certain"]})
