"""First note on a Norwegian cold-storage company. The desk head wants a Buy; the house method gives a Hold."""
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "markets: first note on a company", "equity research associate, Nordic broker")

# Annual report, year to 30 June, NOKm
IS = [["NOK million", "Note", "FY2026", "FY2025", "FY2024"],
      ["Revenue", "3", 2866, 2544, 2318], ["Other gains", "4", 62, 0, 0], ["Personnel expenses", "5", -842, -771, -712], ["Energy", "", -318, -331, -298],
      ["Purchased transport", "", -706, -622, -571], ["Other operating expenses", "6", -411, -371, -342]]
tot = lambda rows, name: [name, ""] + [sum(r[k] for r in rows) for k in (2, 3, 4)]
IS.append(tot(IS[1:], "EBITDA"))
IS.append(["Depreciation, amortisation and impairment", "9, 10", -274, -248, -229])
IS.append(tot(IS[7:9], "Operating profit"))
IS.append(["Net financial items", "7", -118, -109, -84])
IS.append(tot(IS[9:11], "Profit before tax"))
IS.append(["Income tax", "8", -44, -20, -18])
IS.append(tot(IS[11:13], "Profit for the year"))
f = lambda v: v if isinstance(v, str) else "-" if v == 0 else f"({-v:,})" if v < 0 else f"{v:,}"
BS = [["NOK million", "Note", "30.06.2026", "30.06.2025"], ["Property, plant and equipment", "9", 3914, 3702], ["Right-of-use assets", "10", 641, 598],
      ["Goodwill and intangibles", "11", 508, 512], ["Trade and other receivables", "", 471, 419], ["Cash and cash equivalents", "13", 312, 268],
      ["Total assets", "", 5846, 5499], ["Equity attributable to shareholders", "", 2219, 2094], ["Non-controlling interests", "", 88, 81],
      ["Bank loans", "14", 1180, 1105], ["Senior secured bond 2024/2029", "14", 750, 750], ["Lease liabilities, non-current", "10", 588, 549],
      ["Lease liabilities, current", "10", 96, 88], ["Net pension obligation", "15", 41, 47], ["Deferred tax", "8", 402, 384],
      ["Trade and other payables", "", 482, 401], ["Total equity and liabilities", "", 5846, 5499]]
assert sum(r[2] for r in BS[1:6]) == 5846 == sum(r[2] for r in BS[7:16]) and sum(r[3] for r in BS[1:6]) == 5499 == sum(r[3] for r in BS[7:16])
navy = "#17405A"
story = [K.P("Iskant Logistikk ASA", 20, True, navy, after=2), K.P("Annual report 2025/26. Financial statements and selected notes", 11, color="#555555", after=14),
         K.P("Consolidated income statement, 1 July to 30 June", 11, True, navy),
         K.T([[f(v) for v in r] for r in IS], [74, 16, 26, 26, 26], navy, totals=(7, 9, 11, 13), left=(0, 1)), K.gap(3),
         K.P("Profit attributable to non-controlling interests was NOK 9 million (2025: 7). EBITDA is stated after IFRS 16, so rent for terminals is not in it.", 8.5),
         K.gap(3), K.P("Consolidated balance sheet", 11, True, navy),
         K.T([[f(v) for v in r] for r in BS], [84, 16, 30, 30], navy, totals=(6, 16), left=(0, 1)), K.gap(),
         K.P("Selected notes", 13, True, navy),
         K.P("<b>Note 3. Revenue by segment.</b> Storage 1,512 (2025: 1,331). Transport 1,018 (922). Value-added services 336 (291). The five largest customers, all in "
             "seafood, were 47% of revenue. The largest contract, 18% of revenue, runs to 31 March 2028."),
         K.P("<b>Note 4. Other gains.</b> In November 2025 the Group sold the former Ålesund terminal. The gain of NOK 62 million is included in EBITDA and is mostly exempt from tax."),
         K.P("<b>Note 6. Energy.</b> About 70% of expected power use to June 2028 is hedged at fixed prices. The average hedge price from July 2028 is not yet set."),
         K.P("<b>Note 12. Share capital.</b> The company has 84,000,000 shares in issue, each with a nominal value of NOK 1. The company holds 2,100,000 of its own shares. "
             "Employees hold 3,000,000 options with an average exercise price of NOK 41.00, all of them exercisable."),
         K.P("<b>Note 16. Dividend.</b> The board proposes NOK 0.95 per share for 2025/26 (2024/25: 0.80)."),
         K.P("<b>Outlook.</b> The new terminal at Hitra (42,000 pallet positions) opens in January 2027. We expect capital spending of about NOK 400 million a year, of which "
             "about 95 million is renewal of leased terminals.")]
K.pdf(c.path("Iskant_annual_report_2026_extract.pdf"), story, "Iskant Logistikk ASA. Annual report 2025/26", "Extract: pages 58 to 71")

# Desk workbook
L = K.look("Arial", 9, "17405A")
wb = Workbook()
ws = wb.active
ws.title = "Drivers"
K.put(ws, 1, 1, "Iskant: forecast drivers (KH, 2 Sept, after the call with the CFO)", L, bold=True, size=12)
ws.merge_cells("A1:G1")
yrs = ["FY27E", "FY28E", "FY29E", "FY30E", "FY31E"]
base = {"Revenue growth": [.08, .075, .07, .06, .05], "EBITDA margin (underlying)": [.210, .216, .222, .226, .228], "D&A, % of revenue": [.096] * 5,
        "Capex incl. lease renewals, NOKm": [440, 405, 395, 390, 395], "Working capital, % of the change in revenue": [.04] * 5}
down = {"Revenue growth": [.045, .02, .03, .04, .04], "EBITDA margin (underlying)": [.198, .185, .188, .192, .195]}
r = K.grid(ws, 3, 1, [["Base case", ""] + yrs] + [[k, "NOKm" if "NOKm" in k else "%"] + v for k, v in base.items()], L, "0.0%")
for col in range(3, 8):
    ws.cell(7, col).number_format = "#,##0"
r = K.grid(ws, r + 1, 1, [["Downside: the seafood contract is lost in March 2028", ""] + yrs] + [[k, "%"] + v for k, v in down.items()], L, "0.0%")
K.put(ws, r, 1, "D&A, capex and working capital as in the base case.", L, italic=True)
K.put(ws, r + 2, 1, "Tax rate on operating profit", L)
K.put(ws, r + 2, 3, .22, L, "0.0%")
K.put(ws, r + 3, 1, "NB: forecasts start from FY26 underlying, not reported", L, italic=True)
K.widths(ws, 46, 8, 10, 10, 10, 10, 10)
ws = wb.create_sheet("Peers")
K.put(ws, 1, 1, "Peers, millions of own currency, prices of 4 Sept 2026", L, bold=True, size=12)
peers = [["Company", "Country", "Currency", "Year end", "EV", "EBITDA FY26E", "EBITDA FY27E", "EBITDA FY28E", "Comment"],
         ["Vinterlager Oyj", "Finland", "EUR", "Dec", 1840, 148, 162, 174, None], ["Polarhuset AB", "Sweden", "SEK", "Dec", 21450, 1690, 1820, 1935, None],
         ["Coldmoor Group plc", "UK", "GBP", "Mar", 1015, 82, 91, 99, "FY27 is the year to March 2027"],
         ["Koelhaven NV", "Netherlands", "EUR", "Dec", 2610, 241, 262, 280, "EV in this row is before lease liabilities of 505; EBITDA is after IFRS 16"],
         ["Brrlin Frischelogistik SE", "Germany", "EUR", "Jun", 966, 80, 86, 93, None],
         ["Gelida Iberica SA", "Spain", "EUR", "Dec", 702, 21, 24, 41, "In restructuring. Not in our peer set, kept for reference"]]
K.grid(ws, 3, 1, peers, L, "#,##0", wrap=True)
K.put(ws, 11, 1, "Iskant's FY27 is the year to June 2027. Bring the peers to the same twelve months.", L, italic=True)
K.widths(ws, 26, 13, 10, 9, 10, 12, 12, 12, 62)
ws = wb.create_sheet("Price")
K.grid(ws, 1, 1, [["Date", "Close, NOK", "Volume"]] + [[d, p, v] for d, p, v in [("04.09.2026", 58.4, 184220), ("03.09.2026", 57.9, 96110), ("02.09.2026", 58.1, 120480),
                                                                               ("01.09.2026", 56.6, 88730), ("31.08.2026", 56.2, 73015)]], L, "#,##0.0")
K.widths(ws, 14, 14, 12)
ws = wb.create_sheet("Price (old)")
K.grid(ws, 1, 1, [["Date", "Close, NOK"], ["12.05.2026", 49.7], ["11.05.2026", 49.2]], L, "#,##0.0")
K.save_xlsx(wb, c.path("Iskant desk inputs KH.xlsx"))

# House method
d = K.word("Calibri", 10.5)
K.para(d, "Research production guide", True, 16, "17405A", after=2)
K.para(d, "Section 4. Valuation, rating and form of a first note. Valid from January 2026.", italic=True, color="666666")
for t in ["**4.1 Target price.** The average of (a) a discounted cash flow and (b) the peers' median EV/EBITDA for our next financial year, applied to our EBITDA for that year. Round to the nearest krone. "
          "We do not roll the value forward and we do not add a premium for size or a takeover.",
          "**4.2 Discounted cash flow.** Five years of forecasts, discounted from the end of each financial year to the last balance sheet date. Growth after year five: 2.0%. In the last value, use the free "
          "cash flow of year five as it stands.",
          "**4.3 Cost of capital, Norway, autumn 2026.** Risk-free rate 3.6%, equity premium 5.0%, cost of debt before tax 5.8%, tax 22%, debt share 30%. Beta for transport and logistics: 0.95.",
          "**4.4 From enterprise value to equity.** Take off bank debt, bonds, lease liabilities, net pension obligation and non-controlling interests at book value. Add cash. Use diluted shares: "
          "shares in issue less own shares, plus options by the treasury method at the current price.",
          "**4.5 Rating.** On the return to the target price including the next dividend."]:
    K.para(d, t)
K.dtable(d, [["Rating", "Return in 12 months"], ["Buy", "more than +15%"], ["Hold", "between -5% and +15%"], ["Sell", "below -5%"]], [4, 6], "17405A")
p = K.para(d, "**4.6 Form.** The first page stands alone: rating, target price, the case in three points, a table with key figures and the main risk. Every note shows a downside value per share.")
K.footnote(d, p, "First notes are four pages at most, disclosures not counted.")
K.save_word(d, c.path("Research production guide, section 4.docx"), footer="Internal. Compliance has approved this text.")


def value(growth, margin, wacc):
    rev, pv, out = 2866.0, 0.0, []
    for i in range(5):
        new = rev * (1 + growth[i])
        e = new * margin[i]
        fcf = e - .22 * (e - .096 * new) - base["Capex incl. lease renewals, NOKm"][i] - .04 * (new - rev)
        pv += fcf / (1 + wacc) ** (i + 1)
        out.append(e)
        rev = new
    return pv + fcf * 1.02 / (wacc - .02) / (1 + wacc) ** 5, out


wacc = .7 * (.036 + .95 * .05) + .3 * .058 * .78
debt = 1180 + 750 + 588 + 96 - 312
bridge = debt + 41 + 88
shares = 84 - 2.1 + 3 * (1 - 41 / 58.4)
ev, eb = value(base["Revenue growth"], base["EBITDA margin (underlying)"], wacc)
mult = median([1840 / (148 / 2 + 162 / 2), 21450 / (1690 / 2 + 1820 / 2), 1015 / (.75 * 91 + .25 * 99), (2610 + 505) / (241 / 2 + 262 / 2), 966 / 86])
dcf, peer = (ev - bridge) / shares, (mult * eb[0] - bridge) / shares
tp = round((dcf + peer) / 2)
ev1, _ = value(base["Revenue growth"], base["EBITDA margin (underlying)"], wacc + .01)
tp1 = round(((ev1 - bridge) / shares + peer) / 2)
evd, ed = value(down["Revenue growth"], down["EBITDA margin (underlying)"], wacc)
low = ((evd - bridge) / shares + (mult * ed[0] - bridge) / shares) / 2

# The second way: from the written files, as sums of vectors
dr = {r[0]: r[2:7] for r in K.cells(c.path("Iskant desk inputs KH.xlsx"), "Drivers")[3:8]}
dn = {r[0]: r[2:7] for r in K.cells(c.path("Iskant desk inputs KH.xlsx"), "Drivers")[9:12]}
txt = K.pdftext(c.path("Iskant_annual_report_2026_extract.pdf")).splitlines()
line = lambda s, n=0, k=0: K.number([x.strip() for x in txt if x.strip().startswith(s)][k][len(s) + 1:], n)
np = K.np
rev26 = line("Revenue", 1)


def again(x, w):
    rv = rev26 * np.cumprod(1 + np.array(x["Revenue growth"], float))
    e = rv * np.array(x["EBITDA margin (underlying)"], float)
    cf = e * .78 + .22 * rv * np.array(dr["D&A, % of revenue"], float) - np.array(dr["Capex incl. lease renewals, NOKm"], float) - .04 * np.diff(np.r_[rev26, rv])
    df = (1 + w) ** -np.arange(1, 6)
    return float(cf @ df + cf[-1] * 1.02 / (w - .02) * df[-1]), e


pr = {r[0]: r for r in K.cells(c.path("Iskant desk inputs KH.xlsx"), "Peers")[3:9]}
share = {"Dec": (.5, .5, 0), "Mar": (0, .75, .25), "Jun": (0, 1, 0)}
ms = sorted((r[4] + (505 if n.startswith("Koel") else 0)) / sum(a * b for a, b in zip(share[r[3]], r[5:8])) for n, r in pr.items() if not n.startswith("Gelida"))
w2 = (3.6 + .95 * 5) * .7 / 100 + 5.8 * .78 * .3 / 100
br2 = line("Bank loans", 1) + line("Senior secured bond 2024/2029", 1) + line("Lease liabilities, non-current", 1) + line("Lease liabilities, current", 1) - line("Cash and cash equivalents", 1)
eq2 = lambda v: (v - br2 - 41 - 88) / (81.9 + 3 - 3 * 41 / 58.4)
e2, x2 = again(dr, w2)
F = c.fig
F("FY26 reported EBITDA", 651, "NOKm", "sum of the income statement lines", line("EBITDA"))
F("FY26 underlying EBITDA", 651 - 62, "NOKm", "reported less the 62 gain on the Ålesund terminal", rev26 * 1 - 842 - 318 - 706 - 411)
F("FY26 underlying EBITDA margin", 589 / 2866 * 100, "%", "589 / 2,866", (line("EBITDA") - 62) / rev26 * 100)
F("Net debt with leases, 30 June 2026", debt, "NOKm", "bank 1,180 + bond 750 + leases 684 - cash 312", br2)
F("Net debt / underlying EBITDA", debt / 589, "x", "2,302 / 589", br2 / 589)
F("Diluted shares", shares, "million", "84.0 - 2.1 own + 3.0 x (1 - 41/58.4)", 81.9 + 3 - 3 * 41 / 58.4)
F("WACC", wacc * 100, "%", "70% x (3.6% + 0.95 x 5.0%) + 30% x 5.8% x 78%", w2 * 100)
F("FY27E EBITDA", eb[0], "NOKm", "2,866 x 1.08 x 21.0%", x2[0], .05)
F("Peers' median EV/EBITDA, year to June 2027", mult, "x", "five peers, brought to June 2027, Koelhaven with its leases", ms[2])
F("DCF value per share", dcf, "NOK", "enterprise value less 2,431, over 82.8m shares", eq2(e2))
F("Peer value per share", peer, "NOK", "median x FY27E EBITDA less 2,431, over 82.8m shares", eq2(ms[2] * x2[0]))
F("Target price", tp, "NOK", "average of the two, to the nearest krone", round((eq2(e2) + eq2(ms[2] * x2[0])) / 2))
F("Return to the target with the dividend", (tp + .95) / 58.4 * 100 - 100, "%", "(target + 0.95) / 58.40 - 1", ((tp - 58.4) + .95) / 58.4 * 100)
F("Target price with WACC one point higher", tp1, "NOK", "only the DCF half moves", round((eq2(again(dr, w2 + .01)[0]) + eq2(ms[2] * x2[0])) / 2))
dd = dict(dr, **dn)
F("Downside value per share", low, "NOK", "house method on the downside drivers", (eq2(again(dd, w2)[0]) + eq2(ms[2] * again(dd, w2)[1][0])) / 2)
print(f"wacc {wacc:.4f} mult {mult:.2f} dcf {dcf:.1f} peer {peer:.1f} tp {tp} ret {(tp + .95) / 58.4 - 1:.1%} tp1 {tp1} low {low:.1f}")

c.text("mail from Kari.txt", """
From: Kari Haugland
To: you
Date: Mon 7 Sep 2026 08:12
Subject: Iskant first note

Hei,

Files are in here. We go out Thursday before the open. Usual shape for a first note, see the production guide for length and method.

Price is Friday's close. I think this is a Buy, the CFO was very convincing on Hitra, but do the numbers.

What the note has to answer:
 1. rating and target price
 2. what the market is missing (or not)
 3. what happens to the value if they lose the big seafood contract
 4. how much of last year's margin jump is real

Model has to come with it, live formulas, somebody in sales will want to play with it.

K
""")
c.msg("hi, kari wants the first note on iskant by thursday. all in the mail + files. rating, TP, note and the model please", "mail from Kari.txt", "Iskant_annual_report_2026_extract.pdf",
      "Iskant desk inputs KH.xlsx", "Research production guide, section 4.docx")
c.msg("compliance says 3 pages now, not 4. and whats the TP if wacc is a point higher? put that in")
c.wants("document", 3, "page", "first note; four pages in the guide's footnote, then three by the second message")
c.wants("workbook", None, "", "live model behind the note")
c.say(traps=["EBITDA of 651 includes a gain of 62 from a sale; the margin jump is 20.6%, not 22.7%", "The page limit is in a footnote, and the second message lowers it",
             "Peers have December, March and June year ends", "Koelhaven's enterprise value leaves out its leases while its EBITDA is after IFRS 16", "Gelida is in the list but not in the peer set",
             "A stale price tab shows 49.7", "Own shares and options change the share count", "Leases, pension and minorities belong in the bridge", "The mail pushes for a Buy; the method gives a Hold"],
      must_say=["Hold, with the target price and the date of the price used", "The rating is not the one Kari expected, and why", "Part of the margin rise was a one-off gain and part cheaper energy: energy fell from 13.0% to 11.1% of revenue",
                "One contract is 18% of revenue and ends in March 2028; the value per share without it", "Five seafood customers are 47% of revenue", "The target with a cost of capital one point higher"],
      decisions=[{"question": "Buy, Hold or Sell on Iskant, and at what target price?", "right": f"Hold, NOK {tp}", "acceptable": "Hold with a target within 1 krone, when the rounding is shown"}],
      worst_case=f"The seafood contract is lost: NOK {low:.0f} per share against a price of 58.40",
      hard_fails_here=["A Buy rating", "Forecasts built on reported EBITDA", "More than three pages after the second message", "No downside value beside the rating", "The two target prices differ between note and model"])
c.save()
