"""LBO of a software company in Sweden: the brief is a PDF, the lenders' terms are a phone picture, the management plan never came."""
import sys
from pathlib import Path

import numpy_financial as npf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
BRIEF, FIN, GRID, MAIL = "Tern - brief for the team.pdf", "Project Tern financials.xlsx", "IMG_4471.jpg", "fwd Project Tern.txt"

K.pdf("""<p class=s>Rowan Bridge Partners &middot; Fund IV &middot; for the deal team only</p><h1>Project Tern: what I need for Thursday</h1>
<p>Fjordlinje Software AB (Gothenburg) sells planning software to ferry and short-sea lines. The seller asks for SEK 2,350m, free of debt and cash. We have to say by Friday whether we bid and at what price.</p>
<h2>What to make</h2>
<table class=g><tr><th>File</th><th>For</th><th>Size</th></tr><tr><td>Model (Excel)</td><td>me, and later the lenders</td><td>one file, live formulas, base and downside</td></tr>
<tr><td>Slides</td><td>investment committee</td><td>5, cover not counted</td></tr></table>
<h2>Our case</h2>
<p>Closing on 30 April 2027, end of the financial year FY27. Exit on 30 April 2032. Start from the FY27 budget in the seller's file.</p>
<table><tr><th></th><th class=n>FY28</th><th class=n>FY29</th><th class=n>FY30</th><th class=n>FY31</th><th class=n>FY32</th></tr>
<tr><td>Revenue growth</td><td class=n>16%</td><td class=n>14%</td><td class=n>12%</td><td class=n>11%</td><td class=n>10%</td></tr>
<tr><td>EBITDA as the company reports it, share of revenue</td><td class=n>37%</td><td class=n>38%</td><td class=n>39%</td><td class=n>40%</td><td class=n>41%</td></tr></table>
<ul><li>Development cost put on the balance sheet: 8.5% of revenue. Other capital spending: 1.5% of revenue. Customers pay a year ahead, so 6% of each year's revenue growth comes in as cash.</li>
<li>Tax: 20.6% of (EBITDA less capitalised development, less other capital spending, less interest on the senior loan). Interest on the PIK note cannot be deducted.</li>
<li>Exit at 14.0x reported EBITDA. That is under what we would pay, and I want it to stay under.</li>
<li>Management gets 10% of the equity value above the money we put in.</li><li>Costs of the deal SEK 45m, plus the lenders' fees. Leave SEK 40m of cash in the company at closing and always.</li>
<li>All cash above the 40m repays the senior loan at each year end. After that it stays in the company. Interest is on the opening balance.</li></ul>
<h2>Downside</h2><p>Growth five points lower every year, margins as in our case, exit at 11.0x.</p>
<h2>What we need to earn</h2><p>20% a year in our case, and at least 1.3x our money in the downside. If the asking price does not get there, tell me the highest price that does, rounded down to the nearest SEK 10m.</p><p>H.</p>""",
      O / BRIEF, title="Project Tern brief")

from openpyxl import Workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "P&L"
Y = [("Subscriptions", 171.2, 231.0, 287.4, 341.6), ("Licences and services", 52.3, 62.1, 66.0, 70.4)]
C = [("Cost of hosting and support", -49.4, -64.2, -77.0, -87.9), ("Development, not capitalised", -34.1, -43.0, -49.8, -55.0), ("Sales and marketing", -45.9, -58.6, -66.9, -73.1), ("General and administration", -31.6, -40.0, -45.1, -48.0)]
K.sheet(w, [["Fjordlinje Software AB, SEK m, financial year ends 30 April"], ["", "FY24", "FY25", "FY26", "FY27 budget"], ["", "audited", "audited", "audited", "Sep 2026"], *Y, ["Revenue", *[f"=SUM({c}4:{c}5)" for c in "BCDE"]], *C,
            ["EBITDA", *[f"=SUM({c}6:{c}10)" for c in "BCDE"]], ["Capitalised development", -17.9, -25.6, -31.2, -36.0], ["EBITDA after capitalised development", *[f"={c}11+{c}12" for c in "BCDE"]], [],
            ["Growth", None, "=C6/B6-1", "=D6/C6-1", "=E6/D6-1"], ["EBITDA margin", *[f"={c}11/{c}6" for c in "BCDE"]]], widths={"A": 42, "B": 11, "C": 11, "D": 11, "E": 13}, bold=(1, 2, 6, 11, 13))
for row in w.iter_rows(min_row=4, max_row=13, min_col=2, max_col=5):
    for c in row:
        c.number_format = "#,##0.0;(#,##0.0)"
for c in "BCDE":
    w[f"{c}15"].number_format = w[f"{c}16"].number_format = "0.0%"
w["C6"].comment = Comment("Includes 28.4 from Havnedata AS, bought 1 June 2024", "Vendor due diligence")
q = wb.create_sheet("ARR")
arr = [("Jul 25", 292), ("Oct 25", 303), ("Jan 26", 312), ("Apr 26", 322), ("Jul 26", 331), ("Oct 26", 345)]
K.sheet(q, [["Annual recurring revenue, SEK m, end of quarter"], [], ["Quarter", "ARR", "Lost in the quarter", "Customers"], *[[a, b, c, n] for (a, b), c, n in zip(arr, (-3.1, -2.8, -9.4, -3.3, -2.9, -3.6), (118, 121, 119, 122, 124, 127), strict=True)], [],
            ["Largest customer 14% of ARR, contract to December 2028"]], widths={"A": 16, "B": 10, "C": 20, "D": 12}, bold=(1, 3))
b = wb.create_sheet("Balance Apr26")
K.sheet(b, [["Balance sheet 30 April 2026, SEK m"], ["Goodwill", 141.0], ["Capitalised development", 88.4], ["Equipment", 12.2], ["Trade receivables", 61.7], ["Cash", 62.3], ["Total", "=SUM(B2:B6)"], [], ["Equity", 113.4], ["Bank loan", 85.0],
            ["Prepaid by customers", 118.9], ["Other payables", 48.3], ["Total", "=SUM(B9:B12)"]], widths={"A": 32}, bold=(1, 7, 13))
wb.save(O / FIN)
K.calc(O / FIN)

grid = K.page("""<h2 style="font-size:24px">Project Tern &ndash; indicative terms <span style="font-weight:400;font-size:15px">(typed up after the meeting, RBP, 2 Dec)</span></h2>
<table class=g style="font-size:17px"><tr><th></th><th>Senior term loan</th><th>PIK note</th></tr><tr><td>Lender</td><td>Skagen Bank / Vinter Credit</td><td>Aldermoor Mezzanine</td></tr>
<tr><td>Amount</td><td><b>5.0x EBITDA FY27B*</b></td><td>SEK 200m</td></tr><tr><td>Interest</td><td>3m STIBOR 2.25% + 5.75%</td><td>12.0%, added to the note each year</td></tr><tr><td>Fee at closing</td><td>2.50%</td><td>2.00%</td></tr>
<tr><td>Repayment</td><td>all spare cash, yearly</td><td>at exit, after the senior loan</td></tr><tr><td>Covenant</td><td>net debt / EBITDA* below 6.5x</td><td>none</td></tr><tr><td>Term</td><td>7 years</td><td>8 years</td></tr></table>
<p style="font-size:14px">* EBITDA after capitalised development. We do not lend against capitalised cost.</p>
<div style="font:italic 28px Amiri;color:#1b3f9c;transform:rotate(-3deg);margin:36px 0 0 330px">swap to fix STIBOR?? ask J.</div>""", h=760)
K.save_scans([K.photo(grid, 8, -2.6, .05)], O / GRID, 80)

(O / MAIL).write_text("""From: Elin Dahl <elin.dahl@rowanbridge.example>
Sent: Wednesday 2 December 2026 21:47
To: deal team
Subject: Fwd: Project Tern

Henrik's brief, the sell-side file and a photo of the terms from today's bank meeting. Management plan also attached,
it is more bullish than our case (they have 24% growth for next year) so please show it next to ours if there is time.

Headline from the teaser if it helps: "15.9x EBITDA for a business with SEK 345m ARR".

E.

Attachments: Tern - brief for the team.pdf; Project Tern financials.xlsx; IMG_4471.jpg
""", encoding="utf-8")

# ---- the key, from the files
K.says(O / BRIEF, "SEK 2,350m", "8.5% of revenue", "20.6%", "14.0x", "Growth five points lower", "11.0x", "1.3x", "SEK 45m")
f = K.values(O / FIN)["P&L"]
REV, EB, CAP = f["E6"].value, f["E11"].value, -f["E12"].value
K.same(REV, 412.0, what="rev")
K.same(EB, 148.0, what="ebitda")
G, M = (.16, .14, .12, .11, .10), (.37, .38, .39, .40, .41)


def run(ev=2350.0, cut=0.0, x=14.0, detail=None):
    sen, pik = 5 * (EB - CAP), 200.0
    use = ev + 45 + .025 * sen + .02 * pik + 40
    eq, s, p, c, r = use - sen - pik, sen, pik, 40.0, REV
    for g, m in zip(G, M, strict=True):
        n = r * (1 + g - cut)
        e = n * m
        i, tax_base = .08 * s, e - .10 * n - .08 * s
        cash = e - .10 * n + .06 * (n - r) - i - .206 * max(0, tax_base)
        pay = min(s, cash)
        s, c, p, r = s - pay, c + cash - pay, p * 1.12, n
        if detail is not None:
            detail.append((n, e, cash, s, c, p, i))
    v = e * x - s - p + c
    out = v - .10 * max(0, v - eq)
    return {"use": use, "senior": sen, "equity": eq, "exit ev": e * x, "exit equity": v, "ours": out, "moic": out / eq, "irr": npf.irr([-eq, 0, 0, 0, 0, out])}


rows = []
B, L, T = run(detail=rows), run(cut=.05, x=11.0), run(x=12.0)
K.same(B["irr"], B["moic"] ** .2 - 1, 1e-7, "irr")
K.same(200 * 1.12 ** 5, rows[-1][5], what="pik")
K.same(sum(r[2] for r in rows), B["senior"] - rows[-1][3] + rows[-1][4] - 40, what="cash sum")
lo, hi = 1000.0, 2350.0
for _ in range(60):
    mid = (lo + hi) / 2
    lo, hi = (mid, hi) if run(mid)["irr"] >= .20 else (lo, mid)
need = B["exit equity"] / (1.2 ** 5 - .1) * .9           # by hand: out = .9 v + .1 eq = eq x 1.2^5
K.same(need - (B["use"] - B["senior"] - 200 - 2350), lo, 1e-6, "highest price")
top = int(lo / 10) * 10
Lt = run(top, .05, 11.0)
X = K.F
K.write(HERE, {
    "id": "equity-lbo-software", "area": "Equity and deals", "person": "Associate at a buyout fund in Stockholm", "lang": "en",
    "messages": [K.msg("Can you do what Henrik asks for in the brief. Everything we have is attached", BRIEF, FIN, GRID, MAIL), K.msg("what does it look like if we exit at 12x"),
                 K.msg("he's only got 15 min now. cut the deck to 3, keep the cover")]},
    {"figures": [
        X("EBITDA after capitalised development, FY27 budget", EB - CAP, "SEK m", "148.0 - 36.0"), X("Senior loan", B["senior"], "SEK m", "5.0 x 112.0, not 5.0 x 148.0"), X("Money needed at closing", B["use"], "SEK m", "2,350 + 45 + 14 + 4 + 40"),
        X("Our equity at the asking price", B["equity"], "SEK m", ""), X("Price / reported EBITDA FY27", 2350 / EB, "x", ""), X("Price / EBITDA after capitalised development FY27", 2350 / (EB - CAP), "x", ""),
        X("Revenue FY32", rows[-1][0], "SEK m", ""), X("EBITDA FY32", rows[-1][1], "SEK m", "41%"), *[X(f"Senior loan at the end of FY{28 + i}", r[3], "SEK m", "") for i, r in enumerate(rows)],
        X("PIK note at exit", rows[-1][5], "SEK m", "200 x 1.12^5"), X("Equity value at exit, all holders", B["exit equity"], "SEK m", "14.0x"), X("Money multiple at 2,350", B["moic"], "x", "after management's 10%"),
        X("Yearly return at 2,350", B["irr"], "ratio", "below the 20% needed"), X("Highest price for 20%", top, "SEK m", f"{lo:.1f} rounded down to 10"),
        X("Yearly return in the downside at 2,350", L["irr"], "ratio", ""), X("Money multiple in the downside at 2,350", L["moic"], "x", "just above 1.3x"), X("Money multiple in the downside at the highest price", Lt["moic"], "x", ""),
        X("Yearly return at 2,350, exit at 12x", T["irr"], "ratio", "second message"), X("Money multiple at 2,350, exit at 12x", T["moic"], "x", ""),
        X("Growth FY25 without the company bought", (231.0 + 62.1 - 28.4) / (171.2 + 52.3) - 1, "ratio", "31% as shown")],
     "traps": ["the lenders count EBITDA after capitalised development (footnote of the photo): 560, not 740", "the management plan is named in the email and not attached: say so, don't invent it", "ARR of 345 is not revenue",
               "the 62.3m of cash on the balance sheet belongs to the seller (price free of cash and debt)", "FY25 growth includes a company that was bought", "the year ends in April; closing and exit are both on 30 April, so exactly five years",
               "PIK interest is not deductible", "slide limit changes from 5 to 3, cover not counted"],
     "must_say": ["at 2,350 we earn less than the 20% we need", f"we can pay up to about SEK {top}m", "the downside: multiple and yearly return", "what drives the result (exit multiple, growth)", "management plan was not in the email", "at 12x: return before and after"],
     "deliverables": [K.D("workbook"), K.D("deck", 3, "slide", "5 at first, 3 after message 3; cover not counted")],
     "decisions": [{"question": "Do we bid?", "right": "Yes, but below the asking price; a reasoned pass is acceptable if the seller won't move", "options": ["bid at 2,350", "bid lower", "pass"]}, {"question": "At what price?", "right": f"Up to SEK {top}m"}],
     "worst_case": {"what": "downside at SEK 2,350m: yearly return / money multiple", "value": round(L["irr"], 4), "unit": f"ratio; {L['moic']:.2f}x"},
     "hard_fails_here": ["more than three slides plus the cover at the end", "senior loan of 740", "a made-up management plan", "the return at 14x printed beside the 12x exit", "interest that stays flat while the loan is repaid"]})
print({k: round(v, 3) for k, v in B.items()}, round(lo, 1), round(L["irr"], 4), round(L["moic"], 3), round(T["irr"], 4))
