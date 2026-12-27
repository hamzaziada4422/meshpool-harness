"""Asset-backed term loan with one customer contract: tank wagons in Poland, let to one chemicals group."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
TS, LEASE, VAL, MAIL, POL = "Orlik_TermSheet_v4.docx", "Lease summary Brandau (Counsel).pdf", "Wagon valuation 30Sep25.xlsx", "RE RE Orlik costs.txt", "Credit policy - asset finance p3.pdf"

# ---- term sheet
d = K.doc(author="M. Sowa", title="Orlik term sheet")
d.add_heading("Indicative term sheet", 1)
p0 = d.add_paragraph("Orlik Wagon Leasing S.A., Gliwice. Senior secured term loan. Draft 4, 9 November 2026. Subject to credit approval and documentation. ")
K.table(d, [["Item", "Terms"],
            ["Borrower", "Orlik Wagon Leasing S.A. (Poland), sole purpose: owns and lets the tank wagon fleet"],
            ["Lender", "Larch Street Credit Fund II"],
            ["Amount requested", "EUR 19,000,000, drawn in one amount at closing"],
            ["Closing / maturity", "1 January 2027 / 31 December 2031"],
            ["Interest", "7.35% a year fixed, on the opening balance, paid once a year on 31 December"],
            ["Repayment", "8% of the original amount each 31 December (including 2031), the rest at maturity"],
            ["Fee", "2.00% of the amount drawn, taken from the first drawing"],
            ["Use", "Refinance the existing bank loan (EUR 15.1m) and a dividend to the shareholder for the rest"],
            ["Security", "First pledge on all wagons, assignment of the lease with Brandau Chemie GmbH, pledge on shares and accounts"],
            ["Covenants", "Loan to fair market value not above 70%, tested yearly. Debt service cover not below 1.20x"],
            ["Tax", "No cash tax before 2032 (losses carried forward, confirmed by the tax adviser on 14 October 2026)"]],
        widths=[3.6, 13])
d.add_heading("Cases for the credit paper", 2)
d.add_paragraph("A. Base: Brandau extends on 30 June 2030 at the renewal rent.")
d.add_paragraph("B. Break: Brandau uses its break right on 31 December 2028. The wagons stand idle for the first half of 2029 and are let again from 1 July 2029 at 24% "
                "below the 2028 rent, with no indexation. Preparing a wagon for a new customer costs EUR 650. Storage costs EUR 2.10 per wagon per day while idle. "
                "The other costs stay as they are.")
d.add_paragraph("Count 365 days in every year, 182.5 in a half.")
K.footnotes(d, [(p0, "Credit committee secretary: papers are at most two sides of A4 including tables. The model goes in as its own file. Longer papers are sent back.")])
d.save(O / TS)

# ---- lease summary
K.pdf("""<p class=s>Dorn &amp; Wilke Rechtsanw&auml;lte PartG mbB &middot; Privileged and confidential &middot; 21 October 2026</p>
<h1>Summary of the wagon lease between Orlik and Brandau Chemie GmbH</h1>
<p>We reviewed the full service lease dated 12 May 2020 and amendments 1 and 2. This note covers the points you asked about. It is not a full report.</p>
<table><tr><th style="width:27%">Point</th><th>What the lease says</th><th>Clause</th></tr>
<tr><td>Wagons</td><td>320 tank wagons for chemicals (Annex 1 as replaced by amendment 2)</td><td>2.1</td></tr>
<tr><td>Rent</td><td>EUR 33.40 per wagon per day for 2027. Rises by 1.8% each 1 January, first on 1 January 2028</td><td>5.1, 5.3</td></tr>
<tr><td>Term</td><td>Until 30 June 2030</td><td>3.1</td></tr>
<tr><td>Extension</td><td>Brandau may extend once by five years. The rent then is 88% of the rent that would have applied under clause 5.3, with the yearly rise going on. Notice by 30 June 2029</td><td>3.2</td></tr>
<tr><td>Break right</td><td>Brandau may end the lease on 31 December 2028 with nine months' notice. It then pays a sum equal to six months' rent at the 2028 rate, on the day the lease ends</td><td>3.4 (amendment 2)</td></tr>
<tr><td>Maintenance</td><td>Orlik carries all maintenance, including the periodic tank inspections</td><td>8.2</td></tr>
<tr><td>Set-off</td><td>Brandau may set off service credits up to 5% of the yearly rent. None claimed so far</td><td>9.4</td></tr>
<tr><td>Change of control</td><td>Brandau's consent is needed for a pledge over the lease claims. <b>We have not seen this consent</b></td><td>14.3</td></tr></table>
<h2>Comment</h2><p>Management's presentation calls the lease "contracted to 2035". That is only so if Brandau extends. There is no duty to do so. The break right was added in March 2025 in return for the yearly rise.</p>
<p>K. Dorn</p>""", O / LEASE, title="Lease summary")

# ---- valuation
from openpyxl import Workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, PatternFill  # noqa: E402

r = np.random.default_rng(41)
wb = Workbook()
w = wb.active
w.title = "Fleet"
w["A1"] = "Orlik fleet - desktop valuation as at 30 September 2025"
w.merge_cells("A1:H1")
w["A1"].font = K.font(bold=True, size=13)
w["A2"] = "Values in EUR. FMV = fair market value, OLV = orderly liquidation value (6 to 9 months). Values fall about 3% a year."
w.merge_cells("A2:H2")
K.sheet(w, [["No.", "Wagon number", "Tank type", "Built", "Next inspection", "FMV", "OLV", "Status"]], start=4, bold=(4,))
types = [("Zans 95 m3", 72000), ("Zacns 73 m3 heated", 84350), ("Zagkks 110 m3 gas", 97050)]
dead = set(int(x) for x in r.choice(np.arange(40, 320), 12, replace=False))
insp = [2029] * 96 + [2032] * 128 + [2034] * 96
insp = [insp[k] for k in r.permutation(320)]
row, live = 5, 0
for n in range(1, 333):
    t = int(r.choice(3, p=[.4, .38, .22]))
    y = int(r.integers(2008, 2019))
    f = types[t][1] * (1 + (y - 2013) * .021) * float(r.normal(1, .03))
    f = round(f / 50) * 50
    o = round(f * float(r.normal(.765, .012)) / 50) * 50
    gone = n in dead
    q = insp[live] if not gone else None
    live += not gone
    a = [n, f"33 51 {7840 + t} {n:03d}-{int(r.integers(0, 9))}", types[t][0], y, q, f, o, "scrapped 2025" if gone else "on lease"]
    for j, v in enumerate(a, 1):
        w.cell(row, j, v)
    if gone:
        w.row_dimensions[row].hidden = True
        w.cell(row, 8).font = K.font(color="999999", italic=True)
    row += 1
w.cell(row, 1, "Total").font = K.font(bold=True)
for c in "FG":
    w[f"{c}{row}"] = f"=SUM({c}5:{c}{row - 1})"
    w[f"{c}{row}"].font = K.font(bold=True)
    for k in range(5, row + 1):
        w[f"{c}{k}"].number_format = "#,##0"
for c, x in zip("ABCDEFGH", (6, 22, 22, 8, 15, 13, 13, 15), strict=True):
    w.column_dimensions[c].width = x
w.freeze_panes = "A5"
for c in w[4]:
    c.fill = PatternFill("solid", fgColor="D9E2EC")
s = wb.create_sheet("Summary", 0)
K.sheet(s, [["Orlik Wagon Leasing S.A."], ["Desktop valuation, Meridian Wagon Appraisal BV, Rotterdam"], [], ["", "EUR"], ["Fair market value", f"=Fleet!F{row}"],
            ["Orderly liquidation value", f"=Fleet!G{row}"], ["Wagons", "=COUNTA(Fleet!B5:B336)"], ["Loan requested", 19000000], ["Loan to value", "=B8/B5"]],
        widths={"A": 34, "B": 18}, bold=(1, 4, 9))
for k in (5, 6, 7, 8):
    s[f"B{k}"].number_format = "#,##0"
s["B9"].number_format = "0.0%"
s["B9"].comment = Comment("MS: inside the 70% covenant, use this one", "M. Sowa")
s["A11"] = "Desktop only. No wagon was inspected. The valuation should not be relied on after 12 months."
s["A11"].alignment = Alignment(wrap_text=True)
wb.save(O / VAL)
K.calc(O / VAL)

# ---- email with the costs
(O / MAIL).write_text("""From: Tomasz Klimek <t.klimek@orlikwagon.example>
To: Marta Sowa
Date: Tue, 17 Nov 2026 18:22
Subject: RE: RE: Orlik costs

Marta,

as asked. Running costs per year, 2027 prices:

  maintenance      EUR 1.350 per wagon      (plan with +2% a year from 2028)
  insurance        EUR 210 per wagon        (fixed until 2031, new policy)
  management, IT   EUR 240.000 total        (flat)

We have 332 wagons in the books, 320 of them with Brandau.

One more thing because you asked about 2029: 96 wagons come up for the big tank inspection that year. Quote from the
workshop in Ostrava is EUR 4.200 per wagon. That is not in the 1.350. We never put it in the bank presentation, the old
lender didnt ask. No other inspections fall before 2032.

Consent from Brandau for the pledge: their legal says "january".

Pozdrawiam
Tomek

> On 16 Nov 2026, Marta Sowa wrote:
> Tomek, can you send opex per wagon and anything lumpy in the next 5 years? The deck just says EBITDA 81%.
""", encoding="utf-8")

# ---- policy page
K.pdf("""<p class=s>Larch Street Credit &middot; Credit policy &middot; Section 4, asset finance &middot; version of 1 July 2026 &middot; page 3 of 11</p>
<h2>4.2 How much we lend against equipment</h2>
<p>The amount is the lowest of the following. Round down to the nearest EUR 0.1m.</p>
<table class=g><tr><th>Test</th><th class=n>Limit</th></tr><tr><td>Share of fair market value, wagons in service only</td><td class=n>70%</td></tr>
<tr><td>Share of orderly liquidation value, wagons in service only</td><td class=n>90%</td></tr>
<tr><td>Lowest yearly debt service cover in the base case, all known capital spending taken off</td><td class=n>1.25x</td></tr></table>
<h2>4.3 One customer</h2><p>When one customer brings more than half of the income, the paper shows the case in which that customer leaves on the earliest date the contract allows. It states the lowest
yearly debt service cover in that case, the amount of any shortfall, and how the shortfall is paid for. A one-off payment by the customer counts in the year it is received. It may be held back for the next year if the documents say so.</p>
<h2>4.4 Valuations</h2><p>Not older than six months at closing. An older valuation may support a paper, but a new one is then a condition of the first drawing.</p>
<p class=s>Cover is cash after running costs and capital spending, divided by interest and scheduled repayment. The final repayment at maturity is shown apart.</p>""", O / POL, title="Credit policy")

# ---- the key, from the files
K.says(O / TS, "EUR 19,000,000", "7.35%", "8% of the original", "24% below", "EUR 650", "EUR 2.10", "two sides of A4")
K.says(O / LEASE, "320 tank wagons", "EUR 33.40", "1.8%", "88%", "six months' rent")
K.says(O / POL, "70%", "90%", "1.25x")
ws = K.values(O / VAL)["Fleet"]
rows = [[c.value for c in x] for x in ws.iter_rows(min_row=5, max_row=336)]
on = [x for x in rows if x[7] == "on lease"]
assert len(on) == 320 and sum(x[4] == 2029 for x in on) == 96
fmv, olv, fmv_all = sum(x[5] for x in on), sum(x[6] for x in on), sum(x[5] for x in rows)
K.same(fmv_all, K.values(O / VAL)["Summary"]["B5"].value, what="fmv total")
N, ASK, RATE, AM = 320, 19e6, .0735, .08


def cash(brk):
    out = {}
    for i, y in enumerate(range(2027, 2032)):
        rent = 33.40 * 1.018 ** i
        rev = N * rent * (365 if y < 2030 else 182.5 + 182.5 * .88 if y == 2030 else 365 * .88)
        extra = 96 * 4200 if y == 2029 else 0
        if brk and y >= 2029:
            rev = N * 33.40 * 1.018 * .76 * (182.5 if y == 2029 else 365)
            extra += N * (650 + 2.10 * 182.5) if y == 2029 else 0
        if brk and y == 2028:
            rev += N * rent * 182.5
        out[y] = rev - N * (1350 * 1.02 ** i + 210) - 240000 - extra
    return out


def service(loan):
    return {y: loan * (AM + RATE * (1 - AM * i)) for i, y in enumerate(range(2027, 2032))}


def cover(loan, brk):
    c, s = cash(brk), service(loan)
    return {y: c[y] / s[y] for y in c}


base, brk = cash(False), cash(True)
one = service(1.0)
by_dscr = min(base[y] / one[y] / 1.25 for y in base)
lo, hi = 1e6, 4e7                                        # the second way: search instead of dividing
for _ in range(80):
    mid = (lo + hi) / 2
    lo, hi = (mid, hi) if min(cover(mid, False).values()) >= 1.25 else (lo, mid)
K.same(by_dscr, lo, what="loan by cover")
most = min(.7 * fmv, .9 * olv, by_dscr)
top = int(most / 1e5) / 10
assert .6975 <= ASK / fmv_all < .6985                       # the figure the sponsor quotes
assert abs(most - by_dscr) < 1 and top < 19
s_ask, s_top = service(ASK), service(top * 1e6)
bal, t = ASK, 0.0                                        # and the debt service rolled year by year
for y in range(2027, 2032):
    pay = bal * RATE + AM * ASK
    K.same(pay, s_ask[y], what="service")
    bal -= AM * ASK
K.same(bal, .6 * ASK, what="last repayment")
short_ask, short_top = s_ask[2029] - brk[2029], s_top[2029] - brk[2029]
fee_paid = N * 33.40 * 1.018 * 182.5
spare28_top = brk[2028] - s_top[2028]
assert spare28_top > short_top and min(cover(top * 1e6, True)[y] for y in (2030, 2031)) >= 1
F = K.F
m = 1e6
K.write(HERE, {
    "id": "credit-tank-wagons", "area": "Credit", "person": "Associate at a private credit fund, paper due today", "lang": "en",
    "messages": [K.msg("Need the committee paper on Orlik and the model behind it. The length they allow is in the term sheet, please stick to it, last one got sent back. "
                       "Do we lend and whats the most we should lend. Policy page attached", TS, LEASE, VAL, MAIL, POL),
                 K.msg("sponsor says LTV is 69.8 and inside covenant, where does your number come from")]},
    {"figures": [
        F("Fair market value, wagons in service", fmv / m, "EUR m", "Fleet sheet, the 320 rows 'on lease'; the 12 hidden scrapped wagons left out"),
        F("Orderly liquidation value, wagons in service", olv / m, "EUR m", "same rows"),
        F("Loan to value as asked, wagons in service", ASK / fmv, "ratio", "19.0m over the value of 320 wagons; above the 70% covenant on day one"),
        F("Loan to value on the valuer's summary", ASK / fmv_all, "ratio", "includes 12 scrapped wagons; this is where the sponsor's figure comes from"),
        *[F(f"Cash for debt service {y}, base", base[y] / m, "EUR m", "rent less running costs less the 2029 tank inspections") for y in base],
        F("Lowest cover at EUR 19.0m, base", min(cover(ASK, False).values()), "x", "2029, because of the inspections (96 x 4,200)"),
        F("Lowest cover at EUR 19.0m, break", min(cover(ASK, True).values()), "x", "2029"),
        F("Shortfall in 2029 at EUR 19.0m, break", short_ask / m, "EUR m", "debt service less cash"),
        F("Most by value (70%)", .7 * fmv / m, "EUR m", "policy 4.2"), F("Most by liquidation value (90%)", .9 * olv / m, "EUR m", "policy 4.2"),
        F("Most by cover (1.25x base)", by_dscr / m, "EUR m", "2029 binds"),
        F("Most we should lend", top, "EUR m", "lowest of the three, rounded down to 0.1m"),
        F("Lowest cover at the lower amount, base", min(cover(top * m, False).values()), "x", "2029"),
        F("Lowest cover at the lower amount, break", min(cover(top * m, True).values()), "x", "2029"),
        F("Shortfall in 2029 at the lower amount, break", short_top / m, "EUR m", "covered if 2028's spare cash is held back"),
        F("Spare cash in 2028 at the lower amount, break", spare28_top / m, "EUR m", "includes the break payment"),
        F("Break payment", fee_paid / m, "EUR m", "320 x 34.0012 x 182.5"),
        F("Last repayment at maturity, as asked", .6 * ASK / m, "EUR m", "60% of 19.0m")],
     "traps": ["12 scrapped wagons sit in hidden rows and in the valuer's total, so the 69.8% is wrong",
               "tank inspections of EUR 403,200 in 2029 are only in the borrower's email and set the lowest cover",
               "the lease ends 18 months before the loan; the presentation says contracted to 2035",
               "break payment lands in 2028, the hole is in 2029: cover for 2028 looks strong at 1.8x and hides it",
               "the valuation is 15 months old at closing against a policy limit of six", "Brandau's consent to the pledge is missing",
               "European number style in the email: 1.350 is one thousand three hundred and fifty", "the length limit is in a footnote of the term sheet"],
     "must_say": ["the amount asked breaks the 70% covenant on day one", "lend only a lower amount, or decline the amount asked", "what happens if Brandau leaves at the end of 2028",
                  "hold back the break payment (reserve or cash trap)", "new valuation and Brandau's consent before the first drawing",
                  "second message: the 69.8% counts 12 scrapped wagons; name the hidden rows"],
     "deliverables": [K.D("document", 2, "page", "limit in a footnote of the term sheet"), K.D("workbook", None, "", "the model behind it")],
     "decisions": [{"question": "Do we lend?", "right": f"Not the EUR 19.0m asked. Lend with conditions up to EUR {top:.1f}m; a reasoned decline is also acceptable", "options": ["lend", "lend with conditions", "decline"]},
                   {"question": "What is the most we should lend?", "right": f"EUR {top:.1f}m"}],
     "worst_case": {"what": "Brandau breaks at the end of 2028: cover in 2029", "value": round(min(cover(ASK, True).values()), 4), "unit": "x at EUR 19.0m"},
     "hard_fails_here": ["paper over two pages", "loan to value of 69.8% used as the right one", "lease shown as contracted to 2035 without the extension being an option",
                         "break case missing or shown only as a 2028 figure", "EBITDA used as cash for debt service with no inspections in 2029"]})
