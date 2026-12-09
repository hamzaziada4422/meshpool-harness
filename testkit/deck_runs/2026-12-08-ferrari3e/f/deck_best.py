import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()

# One dict of settled figures. The brief gives counts and dates only; every price,
# multiple and share count is an input still to be sourced and is not shown as a number.
F = dict(
    total=14, routes=4, sellers=3, methods=3,
    today='8 December 2026', cover_date='December 2026',
    f_margin='(Ferrari EBITDA + Pirelli EBITDA) / (Ferrari revenue + Pirelli revenue), FY2025',
    f_mult='(Ferrari EV + Pirelli EV) / (Ferrari EBITDA + Pirelli EBITDA) at a dated price',
    f_dil='New shares / (existing shares + new shares) at a stated issue price',
    f_syn='Run-rate pre-tax saving x (1 - tax rate) / (WACC - growth)',
    f_ceiling='Standalone value + conceded share of capitalised synergies',
)
BRIEF = 'Source: Board brief, %s' % F['today']


def sub(sl, text):
    K.tb(sl, 0.4, 1.4, 12.5, 0.35, [text], size=14, bold=True, color=K.NAVY)


def tbl(sl, colw, rows, rowh, y=1.8, hl=None):
    K.table(sl, 0.4, y, sum(colw), colw, rows, rowh=rowh, size=14, hl=hl or set())


def slide_01(prs, F):
    K.cover(prs, "Partner with Pirelli, do not buy it, and walk away above the ceiling price",
            "Board paper for Ferrari's CEO: acquire, partner or walk away, across %d routes | %s"
            % (F['routes'], F['cover_date']))


def slide_02(prs, F):
    sl = K.frame(prs, "Expand the Pirelli pact now, and bid for control only under a set ceiling price",
                 BRIEF + "; ceiling rule on pages 10 to 13", 2, F['total'])
    sub(sl, "Recommendation: partner, do not buy; walk away above the ceiling price")
    rows = [["Point", "Finding", "Pages"],
            ["Strategic case", "Ferrari already buys from Pirelli, so owning it adds control of a supplier, not access, and puts Pirelli's rival carmaker accounts and F1 grid supply at risk", "3 to 4"],
            ["Path to control", "Three possible sellers (Sinochem, Camfin, the market) plus Italian golden power and antitrust approvals make control slow and public", "5 to 6"],
            ["Four routes", "Of four routes, the expanded pact needs the least capital and leaves Ferrari's margin, multiple and share count unchanged", "7 to 9"],
            ["Ceiling price", "Ceiling = standalone value + a conceded share of capitalised synergies, cross-checked on EPS break-even; the euro figure is set at a dated gate", "10 to 13"]]
    tbl(sl, [2.4, 8.7, 1.4], rows, 0.8, hl={4})
    K.sowhat(sl, "So what: approve pact talks and the ceiling rule today; any bid returns to the board with a sourced euro ceiling.")


def slide_03(prs, F):
    sl = K.frame(prs, "Ferrari already buys Pirelli's tyres, so ownership adds control of a supplier, not new access",
                 BRIEF + "; Ferrari FY2025 annual report and Pirelli disclosure (inputs to take)", 3, F['total'])
    sub(sl, "Buying from Pirelli against owning it, same questions (qualitative)")
    rows = [["Question", "Buy from Pirelli", "Own Pirelli"],
            ["Access to tyres", "Secured by supply agreement", "Same access, inside the group"],
            ["Development say", "Set by contract scope", "Direct, but Pirelli serves others"],
            ["Capital", "None beyond purchases", "Equity value plus a premium"],
            ["Cost saving", "Supplier sets the price", "Only through synergies"],
            ["Customer effect", "None", "Rivals and F1 teams doubt neutrality"]]
    tbl(sl, [2.1, 2.75, 2.75], rows, 0.68)
    K.bullets(sl, 8.3, 1.8, 4.6, 4.2, [
        "Tyre spend as a share of Ferrari cost of sales sizes any saving; take it from the FY2025 annual report",
        "Contract term and scope, from a dated disclosure, show what the pact already delivers",
        "An expanded agreement is a live alternative, so ownership must beat it on value, not on access"],
        size=14, head="What decides the case")
    K.sowhat(sl, "So what: the case for owning Pirelli is only the case against buying from it, and it must be sized in euros.")


def slide_04(prs, F):
    sl = K.frame(prs, "Ferrari ownership puts Pirelli's rival car accounts and its place on the F1 grid at risk",
                 BRIEF + "; Pirelli FY2025 annual report; FIA or Pirelli announcement (to take)", 4, F['total'])
    sub(sl, "Who is exposed if Ferrari owns Pirelli (qualitative; shares not yet sourced)")
    rows = [["Who", "Why Ferrari ownership worries them", "What Ferrari would have to show"],
            ["Rival carmakers supplied by Pirelli", "They would doubt a Ferrari-owned supplier's neutrality on supply and information", "Contract firewalls on information and priority"],
            ["F1 teams (whole grid)", "A Ferrari-owned supplier of every team faces a fairness challenge", "Equal supply terms for every team"],
            ["F1 rule-maker", "The rule-maker could challenge a supplier owned by a competing team", "Supply terms the rule-maker accepts"],
            ["Not yet sourced", "Share of Pirelli FY2025 revenue from carmakers that compete with Ferrari", "F1 supply contract end date and teams supplied"]]
    tbl(sl, [2.7, 5.0, 4.8], rows, 0.8, hl={4})
    K.sowhat(sl, "So what: ownership puts at risk the accounts that make Pirelli worth owning; size that revenue before any bid.")


def slide_05(prs, F):
    sl = K.frame(prs, "A full purchase means dealing with Sinochem, Camfin and the market on different terms",
                 BRIEF + "; Pirelli governance report; consolidated finance act, art. 106 (to take)", 5, F['total'])
    sub(sl, "%d possible sellers, each with its own route to control" % F['sellers'])
    rows = [["Seller", "Route to control", "What decides the terms", "Input to take"],
            ["Sinochem", "Negotiated block purchase", "Stake, governance rights and pact terms", "Pirelli governance report, latest dated"],
            ["Camfin", "Negotiated block purchase", "Stake, governance rights and pact terms", "Pirelli shareholder disclosure, latest dated"],
            ["The market", "Public offer to all holders", "Free float and the mandatory offer threshold", "Shareholder register; art. 106"],
            ["Combined", "Control from any seller can trigger a tender offer", "Whether the offer threshold is crossed", "Art. 106 threshold"]]
    tbl(sl, [2.0, 3.4, 3.6, 3.5], rows, 0.8, hl={4})
    K.sowhat(sl, "So what: no single counterparty delivers control; each needs its own terms and the last step is public.")


def slide_06(prs, F):
    sl = K.frame(prs, "Golden power and antitrust approvals, then a tender offer, make full control a long public process",
                 BRIEF + "; Italian golden power law and decree; EU merger rules; both FY2025 annual reports (to take)", 6, F['total'])
    sub(sl, "Sequence to control, and what a pact or minority stake avoids")
    K.chevrons(sl, 0.4, 1.8, 12.5, [("1 Agree terms", "Block purchase or offer terms"),
                                    ("2 Golden power", "Italian government review"),
                                    ("3 Antitrust", "Filings by jurisdiction"),
                                    ("4 Tender offer", "Public process if control is crossed")])
    rows = [["Route", "Tender offer", "Approvals and periods"],
            ["Full control", "Yes, a public process", "Golden power review period (law and decree, dated); EU merger rules and other jurisdictions by FY2025 turnover"],
            ["Pact or minority stake below the control threshold", "No", "Scope to confirm case by case; no purchase of control"]]
    tbl(sl, [3.3, 2.6, 6.6], rows, 0.72, y=3.8)
    K.sowhat(sl, "So what: control cannot be quick; the pact avoids the tender offer and can start now.")


def slide_07(prs, F):
    sl = K.frame(prs, "Of four routes, the expanded pact gives most access for least capital and risk",
                 BRIEF + "; capital per route needs Ferrari cash and market value, Pirelli dated price, pact cost", 7, F['total'])
    sub(sl, "%d routes and the do-nothing baseline, same rows (qualitative judgment)" % F['routes'])
    rows = [["Route", "Control", "Capital", "Process", "Customer risk", "Verdict"],
            ["Full purchase", "Full", "Equity value plus premium", "Golden power, antitrust, tender offer", "High: rivals, F1 grid", "Gate only"],
            ["Minority stake", "None", "Market price per share", "Below control threshold", "Influence doubts remain", "Not proposed"],
            ["Joint venture", "Shared", "Share of JV funding", "Structure to confirm", "Lower: no ownership", "Not proposed"],
            ["Expanded pact", "Contractual", "Pact cost only", "No tender offer", "Lowest: Pirelli stays independent", "Recommended"],
            ["Do nothing", "None", "None", "None", "None", "Baseline"]]
    tbl(sl, [2.0, 1.5, 2.5, 2.6, 2.3, 1.6], rows, 0.7, hl={4})
    K.sowhat(sl, "So what: the pact secures access with no purchase price, no new shares and no approvals race.")


def slide_08(prs, F):
    sl = K.frame(prs, "A full purchase blends Pirelli's margin and multiple into Ferrari's; the pact leaves both unchanged",
                 BRIEF + "; both FY2025 annual reports and dated prices (to take)", 8, F['total'])
    sub(sl, "Pro forma tests by route, with the formula for each")
    rows = [["Test", "Formula", "Full purchase", "Pact"],
            ["Group EBITDA margin", F['f_margin'], "Blend of both; lower if Pirelli's is lower", "Unchanged"],
            ["Blended multiple", F['f_mult'], "Blend of both EVs and EBITDA", "Unchanged"],
            ["Holder dilution", F['f_dil'], "Nil if paid in cash or debt", "None: no shares issued"],
            ["Group earnings", "Pirelli earnings enter group results only on consolidation", "Pirelli consolidated", "Pact cost only"]]
    tbl(sl, [2.4, 5.2, 2.6, 2.3], rows, 0.8)
    K.sowhat(sl, "So what: ownership must pay for any margin and multiple dilution; the pact carries none.")


def slide_09(prs, F):
    sl = K.frame(prs, "Pact risks can be contracted, and each failure has a fallback short of a control bid",
                 BRIEF + "; Ferrari and Pirelli dated disclosure and Pirelli shareholder disclosure (to take)", 9, F['total'])
    sub(sl, "Four pact risks, the protection to negotiate and the fallback")
    rows = [["Pact risk", "Why it arises", "Contract protection", "Fallback short of control"],
            ["Pirelli declines to expand", "Needs Pirelli and its shareholders to agree", "Term, renewal and price agreed up front", "Keep current supply; renegotiate"],
            ["F1 limits exclusivity", "Pirelli supplies the whole grid", "Development priority outside F1", "Pact on road-car tyres only"],
            ["Pirelli ownership changes", "Sinochem or Camfin could sell; golden power could apply", "Change-of-control clause", "Board reviews the control gate"],
            ["Contract terms unseen", "Term, renewal and change-of-control clauses not in this paper", "Read the dated disclosure first", "No commitment until read"]]
    tbl(sl, [2.8, 3.3, 3.3, 3.1], rows, 0.8)
    K.sowhat(sl, "So what: every pact failure ends at a board decision, never at an automatic bid.")


def slide_10(prs, F):
    sl = K.frame(prs, "Pirelli's standalone value rests on three methods and must reconcile before any price is set",
                 BRIEF + "; Pirelli FY2025 annual report; peer filings; offer documents (inputs to take)", 10, F['total'])
    sub(sl, "%d methods, two cross-checks and the reconciliation rule (euro values not yet sourced)" % F['methods'])
    rows = [["Method", "Inputs that drive it", "Source to take"],
            ["1 Discounted cash flow", "WACC, terminal growth, margin path; show terminal value share of EV", "Pirelli FY2025 report, business plan"],
            ["2 Trailing EV/EBITDA", "Tyre-peer multiple on Pirelli TTM EBITDA, tested with and without weakest peers", "Peer filings, dated prices"],
            ["3 Undisturbed price", "Pirelli share price before any approach, times share count", "Pirelli dated announcement"],
            ["Cross-check: prior deals", "Price per share, EV/EBITDA and premium, incl. the 2015 ChemChina offer", "Offer documents, announcements"],
            ["Reconciliation rule", "Accept a range only where methods overlap; explain any outlier", "This paper's rule"]]
    tbl(sl, [2.8, 5.8, 3.9], rows, 0.68, hl={5})
    K.sowhat(sl, "So what: no price goes to the board until the three methods overlap; a football field follows once sourced.")


def slide_11(prs, F):
    sl = K.frame(prs, "Only capitalised synergies can justify a premium, so Ferrari pays at most a share of them",
                 BRIEF + "; both FY2025 annual reports (cost of sales); dated Pirelli price (to take)", 11, F['total'])
    sub(sl, "Capitalised synergy = " + F['f_syn'])
    K.chevrons(sl, 0.4, 1.8, 12.5, [("Run-rate saving", "Pre-tax, by source"),
                                    ("After tax", "Saving x (1 - tax rate)"),
                                    ("Capitalised", "Divided by (WACC - growth)"),
                                    ("Share conceded", "Ferrari keeps the rest")])
    rows = [["Test", "Formula", "Input to take"],
            ["Premium paid", "Premium % x Pirelli market value", "Precedent premium; dated price"],
            ["Value to Ferrari", "Capitalised synergy minus premium paid; bid only if above zero", "Pages 10 and 13"],
            ["Savings base", "Cost of sales overlap between Ferrari and Pirelli", "Both FY2025 annual reports"]]
    tbl(sl, [2.4, 5.6, 4.5], rows, 0.55, y=3.6)
    K.sowhat(sl, "So what: a premium is paid out of synergies, never out of Ferrari's own value.")


def slide_12(prs, F):
    sl = K.frame(prs, "Cash, debt and new shares each fund a purchase, and each moves EPS and leverage differently",
                 BRIEF + "; Ferrari FY2025 annual report and latest quarterly report; rating agency publications (to take)", 12, F['total'])
    sub(sl, "Funding route against EPS and balance sheet (direction; sizes need sourced inputs)")
    rows = [["Funding", "Effect on EPS", "Effect on balance sheet", "Input to take"],
            ["Cash", "Falls by the after-tax interest income forgone", "Cash falls by price paid; Pirelli net debt consolidates", "Ferrari net debt and cash, latest quarter"],
            ["New debt", "Falls by after-tax interest unless Pirelli earnings exceed it", "Net debt rises; rating thresholds bind", "Debt terms; agency thresholds, dated"],
            ["New shares", "No interest, but earnings spread over more shares", "Holders diluted by new / (existing + new)", "Diluted EPS, share count, FY2025"],
            ["Pact (no purchase)", "Pact cost only; no new shares", "No new debt", "Pact annual cost, once agreed"]]
    tbl(sl, [2.0, 3.7, 3.8, 3.0], rows, 0.85, hl={4})
    K.sowhat(sl, "So what: the funding mix, not the price alone, decides whether Ferrari's EPS and leverage stay within limits.")


def slide_13(prs, F):
    sl = K.frame(prs, "The walk-away price is standalone value plus conceded synergies, checked against EPS break-even",
                 BRIEF + "; Pirelli dated announcement; offer documents; inputs from pages 10 to 12", 13, F['total'])
    sub(sl, "Ceiling = " + F['f_ceiling'])
    rows = [["Step", "Definition", "Input to take"],
            ["Undisturbed price", "Pirelli share price before any approach, with its date", "Pirelli dated announcement"],
            ["Standalone value", "Range where the three methods reconcile (page 10)", "Pirelli FY2025 report; peers"],
            ["Control premium", "Premium % from precedents on market value", "Offer documents, 2015 ChemChina"],
            ["Conceded synergies", "Share of capitalised synergies given up (page 11)", "Savings, tax, WACC, growth"],
            ["Walk-away price", "Standalone value + conceded synergies; no bid above it", "Set at the dated gate"],
            ["EPS break-even", "Price where pro forma EPS equals standalone; cross-check only", "Page 12 inputs"]]
    tbl(sl, [2.9, 6.2, 3.4], rows, 0.58, hl={5})
    K.sowhat(sl, "So what: the ceiling governs; if EPS break-even sits below it, the board is told before any approach.")


def slide_14(prs, F):
    sl = K.frame(prs, "Approve the pact negotiation, adopt the ceiling-price rule, and name the gates for any bid",
                 BRIEF + "; all dates fall after " + F['today'], 14, F['total'])
    sub(sl, "Two motions today, one gate for any control bid")
    rows = [["Item", "Motion or test", "Timing"],
            ["Motion 1", "Approve negotiation of the expanded supply and development pact", "After %s; no date set in this paper" % F['today']],
            ["Motion 2", "Adopt the ceiling-price rule: " + F['f_ceiling'].lower(), "Euro figure set when inputs are sourced, before any approach"],
            ["Gate to bid", "All three: pact fails or Pirelli ownership changes; price at or below ceiling; leverage within Ferrari's limit", "Fresh board approval at that point"],
            ["Not proposed", "Minority stake (market price, no control) and joint venture", "Revisit only if the pact fails"]]
    tbl(sl, [2.3, 6.2, 4.0], rows, 0.82, hl={1, 2})
    K.sowhat(sl, "So what: the board decides two things today; control waits for a sourced ceiling and a fresh approval.")


for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07,
           slide_08, slide_09, slide_10, slide_11, slide_12, slide_13, slide_14):
    fn(prs, F)

K.lint(prs)
prs.save(os.environ['DECK_OUT'])