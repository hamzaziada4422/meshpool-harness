"""Covenant breach and waiver: a care home group that says it is inside its covenants and asks for more room."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
FA, CERT, LET, VOICE = "Larkhill SFA - definitions extract.pdf", "Compliance cert Sep26 DRAFT.xlsx", "Larkhill amendment request.docx", "voice note transcript.txt"

K.pdf("""<p class=s>Larkhill Care Group Limited &middot; Senior facilities agreement dated 8 March 2024 &middot; extract</p>
<h2>26.1 Financial definitions</h2>
<p><b>"Borrowings"</b> means money borrowed under the Facilities. It leaves out (a) any lease treated as a balance sheet liability and (b) the Shareholder Loan, while it is subordinated.</p>
<p><b>"Cash"</b> means cash at bank to which a Group member alone is entitled. Money held for residents or in trust is not Cash.</p>
<p><b>"EBITDA"</b> means operating profit before depreciation and amortisation, <u>after deducting all rent as if the accounting rules of 31 December 2018 still applied</u>, and before Exceptional Items.</p>
<p><b>"Adjusted EBITDA"</b> means EBITDA for the Relevant Period plus Exceptional Items, but the Exceptional Items added may not be more than ten per cent. of EBITDA for that period (before adding them). No account is taken of
cost savings that have not yet been made.</p>
<p><b>"Exceptional Items"</b> means one-off costs of closing a home, of redundancy and of reorganisation. The cost of temporary or agency staff is not an Exceptional Item in any case.</p>
<p><b>"Net Debt"</b> means Borrowings less Cash.</p><p><b>"Relevant Period"</b> means each period of twelve months ending on a Quarter Date.</p>
<h2>26.2 Financial covenants</h2><p>The Parent shall make sure that on each Quarter Date:</p>
<table class=g><tr><th>Quarter Date</th><th class=n>Net Debt to Adjusted EBITDA, not above</th><th class=n>Adjusted EBITDA to Net Finance Charges, not below</th></tr>
<tr><td>31 March 2026 and 30 June 2026</td><td class=n>5.00x</td><td class=n>2.50x</td></tr><tr><td>30 September 2026 to 30 September 2027</td><td class=n>4.75x</td><td class=n>2.50x</td></tr><tr><td>after that</td><td class=n>4.25x</td><td class=n>2.75x</td></tr></table>
<h2>26.5 Equity cure</h2><p>(a) The Parent may cure a breach of the first covenant with new equity or subordinated debt received within 20 Business Days after the certificate was due.<br>(b) The amount is treated as a reduction of Net Debt on the Quarter Date.
It is not added to Adjusted EBITDA and has no effect on the second covenant.<br>(c) No more than two cures over the life of the Facilities and not in consecutive quarters.</p>
<h2>35.1 Amendments and waivers</h2><p>Any term may be waived with the consent of the Majority Lenders: Lenders whose Commitments are more than 66&#8532; per cent. of the Total Commitments.</p>
<p class=s>Schedule 1, as at 30 September 2026: Term Facility GBP 78.0m (drawn), Revolving Facility GBP 15.0m (GBP 9.5m drawn). Lenders: Harrow &amp; Tay Bank 40.0m, Castlegate Debt Partners 28.0m, Nordhaven Bank 25.0m.</p>""",
      O / FA, title="Facilities agreement extract")

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import PatternFill  # noqa: E402

QS = ["Q1 FY26", "Q2 FY26", "Q3 FY26", "Q4 FY26", "Q1 FY27", "Q2 FY27"]
OP, RENT, FIN = [5.50, 5.42, 5.10, 4.60, 4.91, 4.21], [1.10, 1.12, 1.15, 1.15, 1.16, 1.16], [1.60, 1.62, 1.66, 1.70, 1.74, 1.80]
wb = Workbook()
c = wb.active
c.title = "Certificate"
q = wb.create_sheet("Quarters")
K.sheet(q, [["GBP m, year ends 31 March"], ["", *QS], ["quarter to", "30 Jun 25", "30 Sep 25", "31 Dec 25", "31 Mar 26", "30 Jun 26", "30 Sep 26"], ["Operating profit before depreciation (IFRS)", *OP],
            ["Rent paid on leased homes (in depreciation and interest under IFRS 16)", *[-x for x in RENT]], ["EBITDA after rent", *[f"={x}4+{x}5" for x in "BCDEFG"]], ["Net finance charges", *FIN], [],
            ["Occupancy", .914, .911, .902, .894, .887, .880]], widths={"A": 62}, bold=(1, 2, 6))
for row in q.iter_rows(min_row=4, max_row=7, min_col=2):
    for x in row:
        x.number_format = "0.00"
for x in q[9][1:]:
    x.number_format = "0.0%"
a = wb.create_sheet("Adjustments")
K.sheet(a, [["Add-backs, last twelve months, GBP m"], ["Closure of Beech Lodge (Nov 2025)", .9], ["Reorganisation of head office", 1.3], ["Agency staff above normal level", 1.1], ["Savings from new rota system (starts Jan 2027)", .8], ["Total", "=SUM(B2:B5)"]],
        widths={"A": 48}, bold=(1, 6))
b = wb.create_sheet("Debt")
K.sheet(b, [["Debt and cash at 30 September 2026, GBP m"], ["Term Facility", 78.0], ["Revolving Facility", 9.5], ["Lease liabilities (IFRS 16)", 31.4], ["Shareholder loan, subordinated", 12.0], ["Cash at bank", 8.7],
            ["  of which residents' deposits held in trust", 3.1]], widths={"A": 48}, bold=(1,))
f = wb.create_sheet("Forecast")
FE, FD, FF, FX = [3.45, 3.35, 3.80, 4.15], [83.4, 83.0, 81.6, 79.9], [1.82, 1.80, 1.78, 1.76], [1.3, .7, .4, 0]
K.sheet(f, [["Forecast, GBP m"], ["", "Q3 FY27", "Q4 FY27", "Q1 FY28", "Q2 FY28"], ["quarter to", "31 Dec 26", "31 Mar 27", "30 Jun 27", "30 Sep 27"], ["EBITDA after rent, quarter", *FE],
            ["Exceptional items, last twelve months", *FX], ["Net debt as defined", *FD], ["Net finance charges, quarter", *FF], ["Occupancy", .872, .870, .880, .889]], widths={"A": 48}, bold=(1, 2))
for x in f[8][1:]:
    x.number_format = "0.0%"
K.sheet(c, [["Larkhill Care Group Limited"], ["Draft compliance certificate, Quarter Date 30 September 2026"], [], ["", "GBP m"], ["EBITDA, last four quarters", "=SUM(Quarters!C6:F6)"], ["Add-backs", "=Adjustments!B6"],
            ["Adjusted EBITDA", "=B5+B6"], ["Borrowings", "=Debt!B2+Debt!B3"], ["Cash", "=Debt!B6"], ["Net debt", "=B8-B9"], ["Net finance charges", "=SUM(Quarters!C7:F7)"], [],
            ["Net debt to adjusted EBITDA", "=B10/B7", "covenant 4.75x", "=IF(B13<=4.75,\"PASS\",\"FAIL\")"], ["Interest cover", "=B7/B11", "covenant 2.50x", "=IF(B14>=2.5,\"PASS\",\"FAIL\")"], [],
            ["Signed: ____________________  (not signed yet)"]], widths={"A": 44, "B": 12, "C": 18}, bold=(1, 4, 7, 10, 13, 14))
for k in range(5, 12):
    c[f"B{k}"].number_format = "0.00"
for k in (13, 14):
    c[f"B{k}"].number_format = '0.00"x"'
    c[f"D{k}"].fill = PatternFill("solid", fgColor="C6E9C6")
wb.save(O / CERT)
K.calc(O / CERT)

d = K.doc(author="Larkhill Care Group", title="Request for amendment")
d.add_paragraph("Larkhill Care Group Limited\n14 Station Approach, Stafford")
d.add_paragraph("16 November 2026")
d.add_paragraph("To the Lenders under the senior facilities agreement of 8 March 2024")
d.add_heading("Request for more covenant room", 2)
d.add_paragraph("We enclose the draft certificate for 30 September 2026. It shows net debt of 4.03x adjusted EBITDA, well inside the covenant of 4.75x. As winter is always a harder season for our sector we would like to agree more room in good time.")
d.add_paragraph("We ask the Lenders to agree the following from the Quarter Date of 31 December 2026:")
K.table(d, [["Quarter Date", "Net debt to adjusted EBITDA", "Interest cover"], ["31 December 2026", "5.50x", "2.00x"], ["31 March 2027", "5.50x", "2.00x"], ["30 June 2027", "5.25x", "2.10x"], ["30 September 2027", "5.00x", "2.25x"]], right=(1, 2), widths=[5, 6, 4])
d.add_paragraph("In return we offer a fee of 0.25% on the total commitments and a margin 0.50% higher while the first ratio is above 4.75x. Dividends stay blocked during this time.")
d.add_paragraph("For your own tests: one point of occupancy is worth about GBP 0.32m of EBITDA a year. Our shareholder, Fennel Capital, supports the group, as it showed with its cure in September 2024.")
d.add_paragraph("We would be grateful for an answer by 4 December.")
d.add_paragraph("Rebecca Lyle\nChief Financial Officer")
d.save(O / LET)

(O / VOICE).write_text("""[voice note, 1 min 12 s, transcribed automatically]

hi its Graham um so on Larkhill I need two things for thursday. a paper for our committee, two pages, no more, and one
slide for the call with the other two lenders. and do the numbers in a spreadsheet so I can check them. do not trust their
certificate, go to the definitions, Priya thinks theyve missed a few. basic question for committee is do we agree to the
reset or not and on what terms, and is there already a default because if there is then the whole tone changes. show me
what happens if occupancy drops another three points on top of their forecast, spread evenly over the year so a quarter of
the yearly amount in each quarter. oh and careful, the slide goes to Harrow and Nordhaven so none of our own bottom line on
it, just the facts and what we propose. thanks bye
""", encoding="utf-8")

# ---- the key, from the files
K.says(O / FA, "ten per cent", "agency staff is not", "held for residents", "after deducting all rent", "not added to Adjusted EBITDA", "28.0m", "no effect on the second covenant")
w = K.values(O / CERT)
qv = [[x.value for x in r] for r in w["Quarters"].iter_rows(min_row=4, max_row=7, min_col=2, max_col=7)]
ltm = sum(x + y for x, y in zip(qv[0][2:], qv[1][2:], strict=True))
K.same(ltm, sum(qv[2][2:]), what="ltm")
fin = sum(qv[3][2:])
exc = min(.9 + 1.3, .1 * ltm)
adj = ltm + exc
net = 78 + 9.5 - (8.7 - 3.1)
lev, icr = net / adj, adj / fin
cl, ci = w["Certificate"]["B13"].value, w["Certificate"]["B14"].value
assert round(cl, 2) == 4.03, cl
cure = net - 4.75 * adj
K.same((net - cure) / (1.1 * ltm), 4.75, what="cure")
allq, allf = qv[2] + FE, qv[3] + FF


def ahead(k, hit):                                       # k: 1..4 quarters from now
    e = sum(allq[2 + k:6 + k]) - hit * .32 / 4 * k
    f4 = sum(allf[2 + k:6 + k])
    ad = e + min(FX[k - 1], .1 * e)
    cum = hit * .32 / 4 * k                              # the lost cash adds to net debt
    return (FD[k - 1] + cum) / ad, ad / f4


fc, dn = [ahead(k, 0) for k in range(1, 5)], [ahead(k, 3) for k in range(1, 5)]
ask_l, ask_i = [5.5, 5.5, 5.25, 5.0], [2.0, 2.0, 2.1, 2.25]
assert all(x[0] > a or x[1] < b for x, a, b in zip(fc, ask_l, ask_i, strict=True))
F = K.F
wh = ["31 Dec 2026", "31 Mar 2027", "30 Jun 2027", "30 Sep 2027"]
K.write(HERE, {
    "id": "credit-covenant-reset", "area": "Credit", "person": "Portfolio manager at a debt fund, one of three lenders", "lang": "en",
    "messages": [K.msg("Larkhill, see grahams voice note for what he wants. draft cert, letter and the SFA definitions attached", FA, CERT, LET, VOICE),
                 K.msg("committee chair says one page now, not two. slide stays")]},
    {"figures": [
        F("EBITDA after rent, twelve months to 30 Sep 2026", ltm, "GBP m", "Q3 FY26 to Q2 FY27; the certificate adds Q2 FY26 to Q1 FY27"),
        F("Exceptional items that count", exc, "GBP m", "closure 0.9 + reorganisation 1.3 = 2.2, capped at 10% of EBITDA; agency staff and future savings out"),
        F("Adjusted EBITDA", adj, "GBP m", ""), F("Net debt", net, "GBP m", "78.0 + 9.5 - (8.7 - 3.1)"),
        F("Net debt to adjusted EBITDA, 30 Sep 2026", lev, "x", "covenant 4.75x: breach"), F("Interest cover, 30 Sep 2026", icr, "x", "covenant 2.50x: breach"),
        F("Same ratio in the certificate", cl, "x", ""), F("Interest cover in the certificate", ci, "x", ""),
        F("New money needed to cure the first covenant", cure, "GBP m", "net debt less 4.75 x adjusted EBITDA"),
        *[F(f"Net debt to adjusted EBITDA, {n}, their forecast", x[0], "x", "Forecast tab, exceptional items capped at 10%") for n, x in zip(wh, fc, strict=True)],
        *[F(f"Interest cover, {n}, their forecast", x[1], "x", "") for n, x in zip(wh, fc, strict=True)],
        *[F(f"Net debt to adjusted EBITDA, {n}, occupancy 3 points lower", x[0], "x", "0.08 x 3 less EBITDA a quarter, lost cash added to net debt; without the cash effect up to 0.1x lower is fine") for n, x in zip(wh, dn, strict=True)],
        *[F(f"Interest cover, {n}, occupancy 3 points lower", x[1], "x", "") for n, x in zip(wh, dn, strict=True)],
        F("Fee offered", .0025 * 93, "GBP m", "0.25% of 93.0m; our share 0.07m"), F("Our share of the commitments", 28 / 93, "ratio", "neither enough to agree nor, alone, to block: a block needs a third")],
     "traps": ["the certificate sums the wrong four quarters", "agency staff and savings not yet made are added back", "exceptional items are over the 10% cap", "residents' money counted as cash",
               "a cure doesn't help interest cover, so a waiver is needed even if the shareholder pays", "one cure was used in 2024; one is left", "the new levels asked for start in December and leave the September breach open",
               "their own forecast breaks the levels they ask for in every quarter",
               "limit changes from two pages to one", "the slide goes to the other lenders: nothing of our own position on it", "year ends in March"],
     "must_say": ["there is already a breach of both covenants on 30 September 2026", "why the certificate is wrong, item by item, with the size of each", "keep all rights; waive September only on conditions",
                  "whether the levels asked for hold on their own forecast and with occupancy 3 points lower", "new money from the shareholder as a condition, with the amount", "two of the three lenders by size are needed; who"],
     "deliverables": [K.D("document", 1, "page", "two in the voice note, one after message 2"), K.D("deck", 1, "slide"), K.D("workbook")],
     "decisions": [{"question": "Is there already a default?", "right": "Yes, both covenants on 30 September 2026"},
                   {"question": "Do we agree to the reset, and on what terms?", "right": "Not as asked. Waive with conditions (new money, right certificate, higher margin and fee, levels set from right figures); a reasoned refusal is acceptable", "options": ["agree", "agree on conditions", "refuse"]}],
     "worst_case": {"what": "occupancy 3 points below their forecast: highest net debt to adjusted EBITDA", "value": round(max(x[0] for x in dn), 4), "unit": "x"},
     "hard_fails_here": ["the company called compliant", "our own terms or walk-away point on the slide", "paper longer than one page at the end", "leases or the shareholder loan in net debt", "paper and slide with different ratios"]})
