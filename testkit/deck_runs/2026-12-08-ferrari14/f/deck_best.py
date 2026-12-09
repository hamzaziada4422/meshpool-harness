import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- figures: one dict, all from the facts or arithmetic on them ----
F = dict(
    sino=34.1, camfin=26.2, race=410.25, race_lo=314.63, race_hi=436.54,
    pir=6.26, pir_lo=5.55, pir_hi=6.98, y10=5.00, bill=4.25,
    hog_oi=136.8, hog_rev=3490, pii_oi=183.1, pii_rev=5720, wgo_oi=66.2, wgo_rev=2700,
    hog_cap=3.19, pii_cap=3.48, wgo_cap=0.8198,
)
F['blocks'] = F['sino'] + F['camfin']
F['resid'] = 100 - F['blocks']
F['prem_hi'] = (F['pir_hi'] / F['pir'] - 1) * 100
F['gap_hi'] = F['pir_hi'] - F['pir']
F['p30'] = F['pir'] * 1.30
F['p20'] = F['pir'] * 1.20
F['p30_vs_hi'] = (F['p30'] / F['pir_hi'] - 1) * 100
F['gap30'] = F['p30'] - F['pir']
F['ten'] = F['pir'] * 0.10
F['race_pos'] = (F['race'] - F['race_lo']) / (F['race_hi'] - F['race_lo']) * 100
F['pir_pos'] = (F['pir'] - F['pir_lo']) / (F['pir_hi'] - F['pir_lo']) * 100
F['m_hog'] = F['hog_oi'] / F['hog_rev'] * 100
F['m_pii'] = F['pii_oi'] / F['pii_rev'] * 100
F['m_wgo'] = F['wgo_oi'] / F['wgo_rev'] * 100
F['int1b'] = 1000 * F['y10'] / 100
TOTAL = 14
WIKI = "Pirelli and China-Italy relations entries (secondary; verify against Consob register)"
YF = "Yahoo Finance daily closes to 7-8 Dec 2026"


def sub(sl, text, x=0.4, y=1.4, w=7.0):
    K.tb(sl, x, y, w, 0.35, text, size=14, bold=True, color=K.NAVY)


def lib(sl, kind, items, box):
    if K.library(sl, kind, items, box=box) is None:
        K.chevrons(sl, box[0], box[1], box[2], items)


def slide_01(prs, F):
    K.cover(prs, "Walk away from buying Pirelli: partner on supply and development and hold a minority stake only as a gated option",
            "Board paper for Ferrari's CEO and board | December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, f"Walk away from a full Pirelli acquisition and partner: two blocks hold {F['blocks']:.1f}%, and any premium above {F['prem_hi']:.1f}% already pays over the 52-week high",
                 f"Source: Pirelli shareholder list (Jan 2025, secondary); F1 exclusive supplier entry; {YF}; derived sums shown on slides 3 and 9", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['blocks']:.1f}%", "Held by Sinochem and Camfin", f"{F['sino']}% + {F['camfin']}%"),
        ("2027", "F1 exclusive tyre contract ends", "Every team races on Pirelli"),
        (f"{F['prem_hi']:.1f}%", "Premium that equals the 52-week high", f"${F['pir_hi']:.2f} / ${F['pir']:.2f}"),
        ("0", "Bid authority sought today", "Diligence mandate only")], h=1.3)
    K.bullets(sl, 0.4, 2.95, 12.5, 3.0, [
        f"Control is negotiated, not bought: the two blocks need one seller, and Rome's golden power decides who may own Pirelli (Nov 2024 probe, Apr 2025 ruling, Jan 2026 scrutiny).",
        "Ownership does not buy exclusivity: Pirelli supplies every F1 team to 2027, so Ferrari would own its rivals' supplier and invite neutrality demands.",
        f"No priced bid is defensible: Pirelli's share count, EBITDA and net debt, and Ferrari's EPS, are not yet in hand; a 30% premium is ${F['p30']:.2f} a share, {F['p30_vs_hi']:.0f}% above the high.",
        "Decision today: approve a diligence mandate and the three gates on slide 14; default is an expanded supply and development agreement."], size=14, head="Answer: partner, do not acquire")
    K.sowhat(sl, "So what: a supply and development agreement keeps tyre access without risking Ferrari's premium multiple.")


def slide_03(prs, F):
    sl = K.frame(prs, f"Two blocks hold {F['blocks']:.1f}% of Pirelli, so control cannot be bought on the market",
                 f"Source: Pirelli shareholder list as of Jan 2025 and Silk Road Fund sale of 29 May 2024 ({WIKI}); remainder derived", 3, TOTAL)
    sub(sl, "Pirelli register, % of shares (Jan 2025)")
    K.chart(sl, 0.4, 1.8, 7.6, 2.3, ["Pirelli"], [("Sinochem (Marco Polo)", [F['sino']]), ("Camfin", [F['camfin']]), ("Residual", [F['resid']])],
            colors=[K.NAVY, K.ACC, K.LG], fmt='0.0', stacked=True, horizontal=True, legend=True)
    K.kpi_cards(sl, 0.4, 4.4, 7.6, [(f"{F['sino']}%", "Marco Polo (Sinochem)", "No longer controls"),
                                    (f"{F['camfin']}%", "Camfin", "Adding with Italian investors"),
                                    (f"{F['resid']:.1f}%", "Residual", "Not itemised")], h=1.4)
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        f"Sum of the two blocks is {F['blocks']:.1f}% ({F['sino']} + {F['camfin']}); no buyer reaches control without one of them.",
        "Silk Road Fund began selling its whole stake on 29 May 2024 while Camfin and Italian investors added.",
        f"The {F['resid']:.1f}% residual is arithmetic, not an itemised holder list; stakes after the Silk Road sale are not in the facts.",
        "Pull the current Consob register before any approach."], size=14, head="What it means")
    K.sowhat(sl, "So what: any route to control runs through Sinochem or Camfin, so test their appetite first.")


def slide_04(prs, F):
    sl = K.frame(prs, "Golden power, not price, decides who owns Pirelli: Rome ended Sinochem's control in April 2025",
                 f"Source: China-Italy relations and Pirelli entries ({WIKI}); Reuters report of 15 Jan 2026", 4, TOTAL)
    lib(sl, 'timeline_roadmap', [
        ("Nov 2024", "Italy opens a probe into Sinochem over national strategic assets"),
        ("Apr 2025", "Pirelli board finds Sinochem's control ended under the 2023 DPCM and IFRS 10"),
        ("Jan 2026", "Fresh golden power scrutiny as Sinochem and Camfin prepare to end their pact"),
        ("Dec 2026", "Government aims for a passive Sinochem; timing of any approval not in the facts")], (0.4, 1.45, 12.5, 2.9))
    K.bullets(sl, 0.4, 4.55, 12.5, 1.4, [
        "The state cites US-market sales with a Chinese state shareholder; an Italian champion buyer fits that aim, but approvals add time and conditions.",
        "Surprise: the largest holder (34.1%) is not the one who decides; antitrust timing and outcome are not in the facts."], size=14)
    K.sowhat(sl, "So what: open dialogue with the government before any approach and treat golden power as a gate.")


def slide_05(prs, F):
    sl = K.frame(prs, f"Camfin is adding, not selling, so Sinochem's {F['sino']}% is the only block that can plausibly reach Ferrari",
                 f"Source: Pirelli shareholder list Jan 2025 and China-Italy relations entry ({WIKI}); residual derived", 5, TOTAL)
    rows = [["Seller", "Stake", "Position", "Can it deliver?"],
            ["Sinochem (Marco Polo)", f"{F['sino']}%", "No longer in control; state wants it passive", "Yes, as the likely seller"],
            ["Camfin (Tronchetti Provera)", f"{F['camfin']}%", "Strengthened holding with Italian investors", "Unlikely; anchor holder"],
            ["Market residual", f"{F['resid']:.1f}%", "Dispersed, not itemised", "No; cannot give control alone"]]
    K.table(sl, 0.4, 1.45, 12.5, [3.0, 1.3, 4.4, 3.8], rows, rowh=0.7, size=14, hl={1}, align_right_from=9)
    K.bullets(sl, 0.4, 4.5, 12.5, 1.5, [
        "Camfin plus Sinochem already sit at 60.3%; a sale of Sinochem's block to Ferrari would leave Camfin as the other large holder, so Camfin's consent shapes any governance.",
        "Camfin's appetite is the first thing to test; no price or willingness is in the facts."], size=14)
    K.sowhat(sl, "So what: a deal needs Sinochem as seller and Camfin as a partner, not an opponent.")


def slide_06(prs, F):
    sl = K.frame(prs, "Pirelli is the sole Formula 1 supplier to every team through 2027, so owning it means owning rivals' supplier",
                 "Source: 2027 Formula One World Championship entry (secondary; confirm with FIA and Pirelli contract); inference marked", 6, TOTAL)
    rows = [["Issue", "Evidence", "Consequence for Ferrari"],
            ["Customers", "All teams race on Pirelli tyres", "Ferrari would own its competitors' supplier"],
            ["Contract", "Exclusive F1 supply runs to 2027", "Ownership date outlasts the contract; renewal is not Ferrari's to set"],
            ["Reaction", "Non-Ferrari revenue share not in the facts", "Neutrality demands and carmaker reprisal are risks to size"],
            ["Alternative", "Inference: priority access can be contracted", "Test with Pirelli before any equity"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.0, 4.6, 5.9], rows, rowh=0.62, size=14, hl={4}, align_right_from=9)
    K.bullets(sl, 0.4, 4.7, 12.5, 1.3, [
        "Ferrari's exclusivity benefit is capped: rivals keep the same tyre by rule, not by Ferrari's choice.",
        "Most of the technical benefit is available through a development agreement without a customer-conflict liability."], size=14)
    K.sowhat(sl, "So what: ownership adds conflict without adding exclusivity; contract for priority access instead.")


def slide_07(prs, F):
    sl = K.frame(prs, "Of four routes, only a supply and development agreement avoids a control premium, state veto and customer conflict",
                 "Source: shareholder and golden power facts on slides 3-4; F1 contract on slide 6; cost columns are unsized", 7, TOTAL)
    rows = [["Route", "Control premium", "State review", "Customer conflict", "Verdict"],
            ["Full acquisition", "Yes: needs a 34.1% or 26.2% block", "Golden power, antitrust", "Owns rivals' supplier", "Walk away"],
            ["Minority stake", "Smaller outlay, unsized", "Golden power review applies", "Limited, little control", "Gated option"],
            ["Joint venture", "Entity terms unsized", "Likely review, unsized", "Depends on scope", "Not preferred"],
            ["Supply and development agreement", "None", "No change of control", "None beyond 2027 contract", "Recommended"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.9, 2.6, 2.4, 2.5, 2.1], rows, rowh=0.7, size=14, hl={4}, fmt={(4, 4): dict(fill=K.ACC, bold=True, color=K.WHITE)}, align_right_from=9)
    K.bullets(sl, 0.4, 5.0, 12.5, 1.0, [
        "The agreement's cost is unsized: Pirelli must quote the price of priority access before the board compares it with equity routes."], size=14)
    K.sowhat(sl, "So what: start with the agreement; keep a minority stake as an option if Rome and Camfin allow.")


def slide_08(prs, F):
    sl = K.frame(prs, f"Neither stock is distressed: Pirelli trades at {F['pir_pos']:.0f}% of its 52-week range, Ferrari at {F['race_pos']:.0f}%, so no seller is forced",
                 f"Source: {YF}; position = (close - low) / (high - low). Pirelli is Milan-listed in euros; the dollar quote's FX rate and date are not given", 8, TOTAL)
    sub(sl, "Position in 52-week closing range, %", w=5.6)
    K.chart(sl, 0.4, 1.8, 5.6, 4.1, ["Ferrari", "Pirelli"], [("Position", [round(F['race_pos']), round(F['pir_pos'])])],
            colors=[K.NAVY], fmt='0', point_colors=[K.GREY, K.ACC], legend=False)
    rows = [["", "Low", "Close", "High"],
            ["Ferrari (8 Dec)", f"${F['race_lo']:.2f}", f"${F['race']:.2f}", f"${F['race_hi']:.2f}"],
            ["Pirelli (7 Dec)", f"${F['pir_lo']:.2f}", f"${F['pir']:.2f}", f"${F['pir_hi']:.2f}"]]
    K.table(sl, 6.3, 1.45, 6.6, [2.4, 1.4, 1.4, 1.4], rows, rowh=0.5, size=14, align_right_from=1)
    K.bullets(sl, 6.3, 3.2, 6.6, 2.8, [
        "Ferrari's shares sit in the upper half of their range, so paper is rich but issuing it dilutes holders.",
        "Pirelli sits mid-range: no price collapse pushes Sinochem or Camfin to sell.",
        "The opening came from Italian state policy, not commercial failure.",
        "Fix the FX rate and date before any bid arithmetic."], size=14)
    K.sowhat(sl, "So what: with no forced seller, Ferrari would have to pay a full premium for control.")


def slide_09(prs, F):
    sl = K.frame(prs, f"Any premium above {F['prem_hi']:.1f}% pays more than Pirelli has traded for in a year; 30% means ${F['p30']:.2f} a share",
                 f"Source: {YF}; premiums are illustrative arithmetic on the 7 Dec close of ${F['pir']:.2f}", 9, TOTAL)
    sub(sl, "Pirelli share price and illustrative bid prices, $ per share", w=7.4)
    K.chart(sl, 0.4, 1.8, 7.4, 4.1, ["52-week low", "Close 7 Dec", f"52-week high (+{F['prem_hi']:.1f}%)", "+20% premium", "+30% premium"],
            [("Price", [F['pir_lo'], F['pir'], F['pir_hi'], F['p20'], F['p30']])], colors=[K.NAVY], fmt='0.00',
            point_colors=[K.GREY, K.NAVY, K.GREY, K.GREY, K.ACC], legend=False)
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        f"{F['pir_hi']:.2f} / {F['pir']:.2f} = {1 + F['prem_hi'] / 100:.3f}, so an {F['prem_hi']:.1f}% premium equals the high.",
        f"A 30% premium is {F['pir']:.2f} x 1.30 = ${F['p30']:.2f}, {F['p30_vs_hi']:.0f}% above the high and ${F['gap30']:.2f} a share over the close.",
        f"Each 10 points of premium adds ${F['ten']:.2f} a share.",
        "Walk-away rule: pay no more than standalone value plus the share of synergy Ferrari keeps; neither is sized yet."], size=14, head="What it means")
    K.sowhat(sl, "So what: a control premium is paid on top of a price that has never been higher; synergy must cover it.")


def slide_10(prs, F):
    sl = K.frame(prs, f"Listed comparables earn {F['m_wgo']:.1f}% to {F['m_hog']:.1f}% operating margin, so assume dilution until Pirelli's margin is shown",
                 "Source: Harley-Davidson 10-Q (30 Sep 2026), Polaris 10-Q (30 Sep 2026), Winnebago 10-K (FY to 29 Aug 2026); margin = operating income / revenue", 10, TOTAL)
    sub(sl, "Operating margin, % of revenue", w=5.6)
    K.chart(sl, 0.4, 1.8, 5.6, 4.1, ["Harley-Davidson", "Polaris", "Winnebago"], [("Margin", [round(F['m_hog'], 1), round(F['m_pii'], 1), round(F['m_wgo'], 1)])],
            colors=[K.GREY], fmt='0.0', point_colors=[K.GREY, K.GREY, K.ACC], legend=False)
    rows = [["Company", "Market cap", "Op. income / revenue", "Period"],
            ["Harley-Davidson", f"${F['hog_cap']:.2f}B", f"136.8 / 3,490 = {F['m_hog']:.1f}%", "9 months"],
            ["Polaris", f"${F['pii_cap']:.2f}B", f"183.1 / 5,720 = {F['m_pii']:.1f}%", "9 months"],
            ["Winnebago", "$0.82B", f"66.2 / 2,700 = {F['m_wgo']:.1f}%", "Full year"]]
    K.table(sl, 6.2, 1.45, 6.7, [1.9, 1.3, 2.6, 0.9], rows, rowh=0.5, size=14, align_right_from=1)
    K.bullets(sl, 6.2, 3.6, 6.7, 2.4, [
        "These are powersports and RV makers, not tyre peers; they show only an industrial margin range.",
        "Without Winnebago, the weakest, the range is 3.2% to 3.9%; the conclusion holds.",
        "Michelin, Continental, Bridgestone and tyre precedents are not in the facts; Pirelli's and Ferrari's margins must come from their filings."], size=14)
    K.sowhat(sl, "So what: do not argue accretion to the multiple; assume dilution until Pirelli's margin is shown near Ferrari's.")


def slide_11(prs, F):
    sl = K.frame(prs, f"No bid price exists until five missing figures are filed; each $1B of debt costs about ${F['int1b']:.0f}M a year at {F['y10']:.2f}%",
                 f"Source: US Treasury yields via Yahoo Finance, 8 Dec 2026 (dollar benchmarks, not Ferrari's euro cost of debt); ${1.00:.2f}B x {F['y10']:.2f}% = ${F['int1b']:.0f}M", 11, TOTAL)
    rows = [["Missing figure", "Why it decides the price", "Where it comes from"],
            ["Pirelli share count and net debt", "Equity value to enterprise value", "Pirelli annual report"],
            ["Pirelli EBITDA and margin", "Standalone value and multiple effect", "Pirelli annual report"],
            ["Ferrari EPS and share count", "Accretion or dilution per share", "Ferrari annual report"],
            ["Ferrari's euro cost of debt", "Financing cost of any cash bid", "Ferrari debt filings"],
            ["Synergy per share", "Must exceed the premium per share", "Pirelli supply terms, diligence"]]
    K.table(sl, 0.4, 1.45, 12.5, [3.7, 5.0, 3.8], rows, rowh=0.5, size=14, align_right_from=9)
    K.kpi_cards(sl, 0.4, 4.7, 12.5, [
        (f"${F['int1b']:.0f}M", "Pre-tax interest a year per $1B", f"at {F['y10']:.2f}% US 10-year yield"),
        (f"{F['bill']:.2f}%", "US 13-week bill yield", "8 Dec 2026"),
        (f"{F['race_pos']:.0f}%", "Ferrari position in 52-week range", "Paper is rich; issuing it dilutes")], h=1.2)
    K.sowhat(sl, "So what: authorise diligence now; set price discipline only once these five figures are filed.")


def slide_12(prs, F):
    sl = K.frame(prs, "Partner now: a long-dated development agreement with priority access, plus a stake only if golden power allows",
                 "Source: F1 contract term and golden power facts on slides 4 and 6; contract terms and cost are unsized", 12, TOTAL)
    lib(sl, 'process_flow', [
        ("1 Agree scope", "Priority access to development, term beyond 2027"),
        ("2 Price it", "Pirelli quotes the cost of priority access"),
        ("3 Sound out Rome", "Golden power dialogue before any equity talk"),
        ("4 Optional stake", "Only with Camfin and Sinochem agreement")], (0.4, 1.45, 12.5, 2.6))
    K.bullets(sl, 0.4, 4.25, 12.5, 1.75, [
        "The contract term must outlast the 2027 F1 supply contract so access is not lost at renewal.",
        "A stake needs golden power clearance and agreement from Camfin and Sinochem; it is reversible and cheaper than control.",
        "Counter-argument: only ownership locks in tyre development. Answer: a long-dated contract with priority access captures most of it, and the register may reopen later."], size=14)
    K.sowhat(sl, "So what: the agreement is low in cost, reversible and keeps the stake option open.")


def slide_13(prs, F):
    sl = K.frame(prs, "Golden power and rival reaction can change the answer; overpaying is the risk Ferrari controls",
                 f"Source: golden power scrutiny Jan 2026; F1 exclusive contract; ${F['ten']:.2f} = 10% x ${F['pir']:.2f}. Placement is Ferrari judgment, not sourced", 13, TOTAL)
    lib(sl, 'matrix_framework', [
        ("Golden power veto", "State blocks or conditions a bid or stake"),
        ("Neutrality objection", "FIA and F1 object while the 2027 contract runs"),
        ("Overpaying", f"Each 10 points of premium adds ${F['ten']:.2f} a share"),
        ("Agreement terms unsized", "Pirelli declines or prices priority access high")], (0.4, 1.45, 6.6, 4.5))
    K.bullets(sl, 7.3, 1.45, 5.6, 4.5, [
        "Veto: mitigated by early dialogue with the government and an Italian champion framing.",
        "Neutrality: avoided by not owning the supplier.",
        "Rival carmakers may shift volume away from an owned Pirelli; size once non-Ferrari revenue is known.",
        "Overpaying: controlled by the walk-away rule and the synergy gate on slide 14."], size=14, head="Mitigation")
    K.sowhat(sl, "So what: the walk-away rule is the one risk control fully in Ferrari's hands.")


def slide_14(prs, F):
    sl = K.frame(prs, "Approve a diligence mandate and three numeric gates; if none passes, stay with the supply agreement",
                 f"Source: price {YF}; premium per share = ${F['gap_hi']:.2f} at {F['prem_hi']:.1f}% and ${F['gap30']:.2f} at 30% of ${F['pir']:.2f}", 14, TOTAL)
    lib(sl, 'timeline_roadmap', [
        ("Mandate", "Diligence and approach, no bid authority"),
        ("Gate 1", "Pirelli filings in hand, standalone value built"),
        ("Gate 2", "Rome and a willing seller signalled"),
        ("Gate 3", "Synergy per share exceeds premium")], (0.4, 1.45, 12.5, 2.0))
    rows = [["Gate", "Test", "Threshold", "If it fails"],
            ["1 Value", "Share count, EBITDA, net debt filed", "Standalone value reconciles", "Agreement only"],
            ["2 Access", "Golden power and seller signal", "Government and one block open", "Agreement only"],
            ["3 Synergy", "Synergy per share vs premium", f"Above ${F['gap_hi']:.2f} (at {F['prem_hi']:.1f}%) or ${F['gap30']:.2f} (at 30%)", "Agreement only"]]
    K.table(sl, 0.4, 3.65, 12.5, [1.8, 4.0, 4.4, 2.3], rows, rowh=0.5, size=14, align_right_from=9)
    K.tb(sl, 0.4, 5.75, 12.5, 0.3, "Motion: approve the mandate; owners and test dates are set by the board at approval.", size=14)
    K.sowhat(sl, "So what: no gate, no bid; the default is the expanded supply and development agreement.")


prs = K.new_prs()
for f in [slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07,
          slide_08, slide_09, slide_10, slide_11, slide_12, slide_13, slide_14]:
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])