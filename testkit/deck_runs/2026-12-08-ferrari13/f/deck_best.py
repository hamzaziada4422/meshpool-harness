import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.enum.text import MSO_ANCHOR

# ---------- one dict of figures ----------
F = dict(
    race=410.25, race_lo=314.63, race_hi=436.54,
    pir=6.24, pir_lo=5.55, pir_hi=6.98,
    gt=3.11, gt_lo=3.11, gt_hi=10.54, gt_sh=288.0,
    gt_ltd=6.76, gt_cd=1.34, gt_eq=2.63, gt_rev=12.67, gt_ni=-691.0,
    gt_ocf=-764.0, gt_capex=481.0, gt_cash=812.0,
    marco=34.1, camfin=26.2,
)
F['prem10'] = F['pir'] * 0.10
F['hi_up'] = (F['pir_hi'] / F['pir'] - 1) * 100
F['hi_gap'] = F['pir_hi'] - F['pir']
F['held'] = F['marco'] + F['camfin']
F['float'] = 100 - F['held']
F['race_pos'] = (F['race'] - F['race_lo']) / (F['race_hi'] - F['race_lo']) * 100
F['pir_pos'] = (F['pir'] - F['pir_lo']) / (F['pir_hi'] - F['pir_lo']) * 100
F['gt_pos'] = (F['gt'] - F['gt_lo']) / (F['gt_hi'] - F['gt_lo']) * 100
F['race_below'] = (1 - F['race'] / F['race_hi']) * 100
F['gt_mcap'] = F['gt'] * F['gt_sh']
F['gt_debt'] = F['gt_ltd'] + F['gt_cd']
F['gt_pb'] = F['gt_mcap'] / (F['gt_eq'] * 1000)
F['gt_dm'] = F['gt_debt'] * 1000 / F['gt_mcap']
F['gt_nm'] = F['gt_ni'] / (F['gt_rev'] * 1000) * 100

P0 = f"${F['pir']:.2f}"
PR = f"${F['prem10']:.2f}"
SRC_P = "Source: Pirelli company history as summarised on en.wikipedia.org (secondary; replace with Pirelli filings)"
SRC_Y = "Yahoo Finance daily closes to 2026-12-08"
SRC_G = "Goodyear 10-Q filed 2026-11-05 (SEC XBRL, nine months to 2026-09-30); Yahoo Finance close 2026-12-08"


def lib(sl, kind, items, box):
    r = None
    try:
        r = K.library(sl, kind, items, box=box)
    except Exception:
        r = None
    if not r:
        K.chevrons(sl, box[0], box[1], box[2], items)


def sub(sl, text, x=0.4, y=1.4, w=12.5):
    K.tb(sl, x, y, w, 0.35, text, size=14, color=K.NAVY, bold=True)


TOTAL = 14


def slide_01(prs, F):
    K.cover(prs, "Partner, don't bid: a supply and development agreement with Pirelli, not ownership, "
            f"because no synergy pays a premium over {P0} a share",
            "Board paper for Ferrari's CEO | December 2026 | Pirelli close " + P0 + " on 2026-12-08",
            footer="Ferrari N.V.")


def slide_02(prs, F):
    sl = K.frame(prs, f"Partner, don't bid: Pirelli's F1 deal ends after 2027 and no synergy is evidenced, so each 10% premium ({PR} a share) is unfunded",
                 f"Source: Pirelli history (en.wikipedia.org, secondary); Yahoo Finance close 2026-12-08; premium = 10% x {P0}", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("Partner", "Recommendation", "Supply and development agreement"),
        ("~12 months", "To end of F1 deal", "After the 2027 championship"),
        (PR, "Per share per 10% premium", f"On the {P0} close"),
        (f"{F['held']:.1f}%", "Held by Sinochem and Camfin", f"Float at most {F['float']:.1f}%")], h=1.15)
    K.bullets(sl, 0.4, 2.8, 12.5, 3.2, [
        "Ownership buys a contract Ferrari does not control: the F1 role ends after 2027 and must be re-won by contract either way",
        f"Rome has had a golden-power review open since November 2024; Marco Polo ({F['marco']}%) is the only plausible seller, Camfin ({F['camfin']}%) is a buyer",
        f"A full bid costs {PR} a share per 10% paid over {P0}; no synergy per share is evidenced, so the walk-away price is today the market price",
        f"No valuation can be built from the filings on hand; the one tyre peer, Goodyear, trades at {F['gt_pb']:.2f}x book with ${F['gt_debt']:.2f}B debt",
        "Decision: approve a partnership mandate now and three gates before any bid"], size=14, head="Why partner, not acquire")
    K.sowhat(sl, "So what: authorise no price; authorise the work that produces one and the talks that secure supply without a premium.")


def slide_03(prs, F):
    sl = K.frame(prs, "Pirelli's F1 role must be re-won within about 12 months, so owning the supplier does not secure it",
                 SRC_P, 3, TOTAL)
    lib(sl, 'timeline_roadmap', [
        ("2011", "Sole F1 tyre supplier after Bridgestone withdraws"),
        ("2024", "Replaces Dunlop as sole Moto3 and Moto2 supplier"),
        ("Dec 2026", "Today: F1 deal about 12 months from its end"),
        ("After 2027", "F1 deal due to end after the championship"),
        ("2027-2031", "MotoGP sole supplier, replacing Michelin after eleven seasons")], (0.4, 1.45, 12.5, 2.9))
    K.bullets(sl, 0.4, 4.5, 12.5, 1.5, [
        "F2, F3 and F1 Academy are also Pirelli supplies, so the franchise is a bundle of contracts, each with its own end date",
        "Michelin lost MotoGP after eleven seasons: tyre roles change hands by contract, not by who owns the supplier",
        "Whether Ferrari can get priority development access by contract, and at what cost, needs both companies' contracts"], size=14)
    K.sowhat(sl, "So what: the same contract route is open to Ferrari without buying the company; test it against ownership in diligence.")


def slide_04(prs, F):
    sl = K.frame(prs, "Pirelli supplies Ferrari's rivals across F1, F2 and F3, so ownership puts Ferrari in the middle of its competitors' supply",
                 SRC_P + "; neutrality view is judgement", 4, TOTAL)
    rows = [["Series", "Pirelli role", "Term", "If Ferrari owned Pirelli"],
            ["Formula 1", "Sole supplier since 2011", "Ends after 2027", "Every rival team buys from a Ferrari-owned company"],
            ["F2, F3, F1 Academy", "Tyre supplier", "Not in facts", "Feeder series buy from Ferrari-owned supplier"],
            ["Moto3 and Moto2", "Sole supplier from 2024", "Not in facts", "Outside Ferrari's core; no link in facts"],
            ["MotoGP", "Sole supplier, replaces Michelin", "2027-2031", "New series won by contract"]]
    K.table(sl, 0.4, 1.5, 12.5, [2.6, 3.2, 2.0, 4.7], rows, rowh=0.55, size=14, hl={1})
    K.bullets(sl, 0.4, 4.4, 12.5, 1.6, [
        "Pirelli is sole supplier to the whole F1 grid, so rival teams and series organisers would deal with a competitor-owned supplier",
        "No customer revenue split is in the facts, so the revenue at risk from rival-team reaction cannot be sized",
        "The neutrality concern is judgement, not evidence"], size=14)
    K.sowhat(sl, "So what: control adds a neutrality conflict that an agreement avoids; size the exposure from Pirelli's customer split before any approach.")


def slide_05(prs, F):
    sl = K.frame(prs, "Italy, not the market, decides who may hold Pirelli: a golden-power review has run since November 2024",
                 "Source: Pirelli and China-Italy relations pages (en.wikipedia.org, secondary); Reuters reports of 6 and 15 January 2026 as cited there", 5, TOTAL)
    lib(sl, 'timeline_roadmap', [
        ("29 May 2024", "Silk Road Fund begins selling its entire stake"),
        ("30 May 2024", "Pirelli price falls on the sale"),
        ("Nov 2024", "Italy opens golden-power investigation into Sinochem"),
        ("Apr 2025", "Board finds Sinochem's control ended"),
        ("Jan 2026", "Sinochem and Camfin prepare to end governance pact")], (0.4, 1.45, 12.5, 2.9))
    K.bullets(sl, 0.4, 4.5, 12.5, 1.5, [
        "Rome cites US sales with a Chinese state shareholder and wants Sinochem passive, so the state shapes any exit",
        "Camfin and Italian investors added shares as Silk Road left: domestic holders are accumulating, not selling",
        "A Ferrari bid meets the same scrutiny: any purchase of shares is inside the golden-power review"], size=14)
    K.sowhat(sl, "So what: sound out Rome and Camfin before any approach to Sinochem; approval risk is real and timing is not in Ferrari's hands.")


def slide_06(prs, F):
    sl = K.frame(prs, f"Sinochem's {F['marco']}% is the only block that could sell; Camfin's {F['camfin']}% is a buyer, and the float is at most {F['float']:.1f}%",
                 "Source: Pirelli shareholder list as of January 2025 (en.wikipedia.org, secondary, undated; verify against latest Pirelli filing); float = 100% less holders", 6, TOTAL)
    sub(sl, "Pirelli share register, % of shares, January 2025", w=7.6)
    K.chart(sl, 0.4, 1.8, 7.6, 2.2, ["Register"], [("Marco Polo (Sinochem)", [F['marco']]), ("Camfin", [F['camfin']]),
            ("Free float (derived)", [round(F['float'], 1)])], colors=[K.ACC, K.NAVY, K.MG], fmt='0.0', stacked=True, horizontal=True, legend=True)
    K.table(sl, 0.4, 4.2, 7.6, [2.6, 1.2, 3.8], [["Holder", "Stake %", "Likely stance"],
            ["Marco Polo (Sinochem)", f"{F['marco']}", "Only plausible block seller"],
            ["Camfin", f"{F['camfin']}", "Buyer, not seller"],
            ["Two holders together", f"{F['held']:.1f}", "Majority needs one of them"]], rowh=0.42, size=14)
    K.bullets(sl, 8.3, 1.5, 4.6, 4.5, [
        f"Together {F['held']:.1f}% (derived sum), so the float is at most {F['float']:.1f}%",
        "A market-only route cannot reach control without Sinochem or Camfin",
        "Marco Polo International Italy is an intermediate holding company for Sinochem",
        "Percentages are undated and unverified: replace with the latest Pirelli filing before any step"], size=14, head="What it means")
    K.sowhat(sl, "So what: control runs through Sinochem alone, and Rome has said it wants Sinochem passive, not necessarily gone.")


def slide_07(prs, F):
    sl = K.frame(prs, "Of four routes, only the supply and development agreement avoids a premium, an approval review and a neutrality conflict",
                 f"Source: Pirelli shareholders and golden-power items (en.wikipedia.org, secondary); premium = 10% x {P0} (Yahoo Finance close 2026-12-08)", 7, TOTAL)
    rows = [["Route", "Premium paid", "Italian approval", "Rival-team conflict", "F1 beyond 2027", "Verdict"],
            ["Full acquisition", f"{PR} per share per 10%", "Golden-power review", "Yes", "Not secured", "Do not bid"],
            ["Minority stake", "On shares bought", "Review applies to share purchases", "Smaller, unsized", "Not secured", "Not recommended"],
            ["Joint venture", "Terms not in facts", "Not in facts", "Unsized", "Not secured", "Not costed"],
            ["Supply and development agreement", "None", "None evidenced", "No ownership conflict", "Secured only by new contract", "Recommended"]]
    K.table(sl, 0.4, 1.5, 12.5, [2.6, 2.1, 2.3, 1.9, 2.0, 1.6], rows, rowh=0.68, size=14, hl={4})
    K.bullets(sl, 0.4, 5.0, 12.5, 1.0, [
        f"Full control needs Sinochem's {F['marco']}% and, for a majority, more than Camfin's {F['camfin']}%; no route secures F1 beyond 2027 except a contract",
        "Agreement terms and annual cost are unsized: contracts are needed to test them"], size=14)
    K.sowhat(sl, "So what: the agreement delivers the access Ferrari wants without paying for what it cannot control.")


def slide_08(prs, F):
    sl = K.frame(prs, "Five risks sit on the ownership routes, and the F1 lapse and unfunded premium rank highest",
                 f"Source: Pirelli history and China-Italy relations (en.wikipedia.org, secondary); premium = 10% x {P0}; ranking is judgement", 8, TOTAL)
    rows = [["Rank", "Risk", "What the facts show", "Effect"],
            ["1", "F1 lapse after 2027 once Ferrari has paid", "Deal due to end after 2027 championship", "Pays for control of an unrenewed role"],
            ["2", "Premium with no evidenced synergy", f"{PR} a share per 10% over {P0}", "Value transferred to sellers"],
            ["3", "Golden-power veto or conditions", "Review open since November 2024", "Bid blocked or reshaped"],
            ["4", "Sinochem does not sell", f"Pact being ended; {F['marco']}% block", "Bid cannot reach control"],
            ["5", "Leverage if debt-funded", "Ferrari financing and Pirelli debt not in facts", "Unsized"]]
    K.table(sl, 0.4, 1.5, 12.5, [0.8, 3.9, 4.2, 3.6], rows, rowh=0.62, size=14, hl={1, 2})
    K.bullets(sl, 0.4, 5.3, 12.5, 0.7, [
        "A bid bites only if Sinochem sells at a premium that synergy does not cover"], size=14)
    K.sowhat(sl, "So what: the two top risks are the ones a premium cannot buy out; both are avoided by contracting rather than owning.")


def slide_09(prs, F):
    sl = K.frame(prs, "A walk-away price needs standalone value plus synergy, and today the filings give neither",
                 f"Source: Yahoo Finance close 2026-12-08 (Pirelli {P0}, 52-week high ${F['pir_hi']:.2f}); premium arithmetic is ours", 9, TOTAL)
    sub(sl, "Inputs required", w=6.4)
    K.table(sl, 0.4, 1.8, 6.4, [2.6, 3.8], [["Input", "Status"],
            ["Pirelli share count", "Not in facts"], ["Pirelli net debt", "Not in facts"],
            ["Pirelli full-year EBITDA, earnings", "Not in facts"], ["Synergy per share", "$0.00 evidenced"],
            ["Ferrari EPS, net debt, financing", "Not in facts"]], rowh=0.5, size=14)
    sub(sl, f"Premium ladder on the {P0} close", x=7.1, w=5.8)
    rows = [["Premium", "Price", "Over close"]]
    for lab, p in [("0%", F['pir']), ("10%", F['pir'] * 1.10), (f"{F['hi_up']:.1f}% (52-week high)", F['pir_hi']), ("20%", F['pir'] * 1.20)]:
        rows.append([lab, f"${p:.2f}", f"${p - F['pir']:.2f}"])
    K.table(sl, 7.1, 1.8, 5.8, [2.6, 1.6, 1.6], rows, rowh=0.5, size=14, hl={3})
    K.bullets(sl, 0.4, 4.9, 12.5, 1.1, [
        "Walk-away per share = standalone value per share + synergy per share, never more; the synergy term is zero today",
        f"{P0} is a market price, not a valuation; Ferrari's ${F['race']:.2f} is a different security and is not compared with it"], size=14)
    K.sowhat(sl, "So what: the walk-away price today is the market price; fill the formula from Pirelli's filings before any approach.")


def slide_10(prs, F):
    sl = K.frame(prs, f"Ferrari stands at {F['race_pos']:.0f}% of its 52-week range, Pirelli at {F['pir_pos']:.0f}% and Goodyear at {F['gt_pos']:.0f}%: Ferrari's shares are a near-peak currency",
                 SRC_Y + "; position = (close - low) / (high - low)", 10, TOTAL)
    sub(sl, "Position in 52-week closing range, % (0 = low, 100 = high)", w=7.2)
    K.chart(sl, 0.4, 1.8, 7.2, 4.2, ["Ferrari", "Pirelli", "Goodyear"],
            [("Range position", [round(F['race_pos']), round(F['pir_pos']), round(F['gt_pos'])])],
            fmt='0', point_colors=[K.ACC, K.NAVY, K.MG], legend=False)
    K.bullets(sl, 7.9, 1.5, 5.0, 4.5, [
        f"Ferrari ${F['race']:.2f} against a ${F['race_lo']:.2f}-${F['race_hi']:.2f} range, {F['race_below']:.0f}% below its high",
        f"Pirelli {P0} against ${F['pir_lo']:.2f}-${F['pir_hi']:.2f}; the 30 May 2024 drop is outside this window",
        f"Goodyear ${F['gt']:.2f}, its 52-week low (high ${F['gt_hi']:.2f})",
        "How Ferrari would pay is not in the facts; stock as currency is an option to test, not a finding"], size=14, head="What it means")
    K.sowhat(sl, "So what: Ferrari's rich shares could fund a deal, but a high currency is not a reason to pay a premium.")


def slide_11(prs, F):
    sl = K.frame(prs, f"Goodyear, the one tyre peer on file, trades at {F['gt_pb']:.2f}x book with ${F['gt_debt']:.1f}B debt, so it is context, not a price anchor",
                 SRC_G + "; derived: market cap = price x 288.0M shares", 11, TOTAL)
    rows = [["Goodyear measure", "Value", "Basis"],
            ["Market cap", f"${F['gt_mcap']:.1f}M", f"${F['gt']:.2f} x {F['gt_sh']:.1f}M shares"],
            ["Debt", f"${F['gt_debt']:.2f}B", "$6.76B long-term + $1.34B current"],
            ["Equity book value", f"${F['gt_eq']:.2f}B", "At 2026-09-30"],
            ["Price to book", f"{F['gt_pb']:.2f}x", "Market cap / equity"],
            ["Debt to market cap", f"{F['gt_dm']:.1f}x", "Debt / market cap"],
            ["Net loss, 9 months", f"-${abs(F['gt_ni']):.0f}M", f"{F['gt_nm']:.1f}% of $12.67B revenue"],
            ["Operating cash flow, 9 months", f"-${abs(F['gt_ocf']):.0f}M", "To 2026-09-30"],
            ["Capex, 9 months", f"${F['gt_capex']:.0f}M", "Cash $812M at 2026-09-30"]]
    K.table(sl, 0.4, 1.5, 7.9, [3.2, 1.6, 3.1], rows, rowh=0.48, size=14, hl={4})
    K.bullets(sl, 8.6, 1.5, 4.3, 4.5, [
        "A loss-making US peer says little about Pirelli's economics",
        "The market punishes leverage: debt is about 9 times equity value",
        "Michelin, Continental, Bridgestone and tyre precedents are not in the facts",
        "Tesla is a carmaker, not a tyre peer"], size=14, head="Reading it")
    K.sowhat(sl, "So what: margin and multiple dilution stay a hypothesis; source real tyre peers and precedents before any price talk.")


def slide_12(prs, F):
    sl = K.frame(prs, "Three claims must pass before a bid: synergy per share above the premium, margin held, multiple held",
                 f"Source: Yahoo Finance close 2026-12-08; Goodyear 10-Q filed 2026-11-05; premium = 10% x {P0}", 12, TOTAL)
    cards = [("1", "Synergy beats premium",
              f"Test: synergy per share minus premium per share is above zero. Premium is {PR} a share per 10%. Evidenced synergy today: $0.00. Status: fails."),
             ("2", "Margin held",
              "Test: Pirelli and Ferrari margins from filings, blended. Neither margin is in the facts. Status: untested."),
             ("3", "Multiple held",
              f"Reference: the one tyre peer trades at {F['gt_pb']:.2f}x book, far from a luxury multiple. Ferrari and Pirelli multiples are not in the facts. Status: untested.")]
    for i, (n, h, t) in enumerate(cards):
        x = 0.4 + i * 4.3
        K.rect(sl, x, 1.5, 4.0, 4.4, K.LG)
        K.badge(sl, x + 0.2, 1.7, 0.5, n)
        K.tb(sl, x + 0.85, 1.7, 3.0, 0.5, h, size=16, bold=True, color=K.NAVY, anchor=MSO_ANCHOR.MIDDLE)
        K.tb(sl, x + 0.2, 2.5, 3.6, 3.3, t, size=14)
    K.sowhat(sl, "So what: one claim fails on the evidence and two cannot be tested; no bid can be tabled until all three pass.")


def slide_13(prs, F):
    sl = K.frame(prs, "The call changes only if Sinochem sells, synergy exceeds the premium and Pirelli re-wins F1 beyond 2027",
                 f"Source: Pirelli history (en.wikipedia.org, secondary); Reuters 15 January 2026 as cited there; premium = 10% x {P0}", 13, TOTAL)
    rows = [["Driver", "Threshold to change the call", "Position today", "Test by"],
            [f"Sinochem's {F['marco']}% block", "Signal of a sale", "Governance pact being ended (Jan 2026)", "Before any approach"],
            ["Synergy per share", f"Above {PR} per 10% premium", "$0.00 evidenced", "Before any approach"],
            ["F1 role", "Renewed beyond 2027", "Due to end after 2027 championship", "End of 2027 season"]]
    K.table(sl, 0.4, 1.5, 12.5, [2.8, 3.4, 3.9, 2.4], rows, rowh=0.6, size=14)
    K.bullets(sl, 0.4, 4.1, 12.5, 1.9, [
        "Strongest counter-argument: ownership gives priority development access; the facts do not say what a contract gives or costs, so this stays a diligence test",
        "Downside of waiting: Sinochem sells to another buyer; Camfin and Italian investors are already adding shares",
        "Downside of bidding: Ferrari pays a premium, then Pirelli loses F1 in 2028"], size=14, head="Scenarios and the counter-argument")
    K.sowhat(sl, "So what: all three drivers have dated tests, so the board can revisit the call on evidence instead of opinion.")


def slide_14(prs, F):
    sl = K.frame(prs, "Approve a partnership mandate and three gates now; table no bid unless every gate clears",
                 f"Source: Pirelli shareholders and F1 items (en.wikipedia.org, secondary); premium = 10% x {P0}", 14, TOTAL)
    lib(sl, 'process_flow', [
        ("Approve mandate", "Negotiate a supply and development agreement with Pirelli"),
        ("Gate 1", f"Sinochem signals a sale of its {F['marco']}% block"),
        ("Gate 2", f"Evidenced synergy per share above {PR} per 10% premium"),
        ("Gate 3", "Pirelli's F1 role renewed beyond the 2027 championship"),
        ("Default", "If any gate fails: no bid, keep the agreement")], (0.4, 1.45, 12.5, 2.7))
    K.bullets(sl, 0.4, 4.3, 12.5, 1.7, [
        "Motion: authorise talks on the agreement and the diligence that fills the walk-away formula; authorise no price and no approach to Sinochem",
        "Diligence: Pirelli filings for shares, debt, EBITDA, earnings and shareholder register; contracts for priority access and cost per year",
        "Owner and calendar for each step: set by the CEO at approval; Gate 3 is tested at the end of the 2027 championship"], size=14, head="Next steps")
    K.sowhat(sl, "So what: the board is asked for a mandate, not a bid; ownership returns only if all three gates clear.")


prs = K.new_prs()
K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
for f in [slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07,
          slide_08, slide_09, slide_10, slide_11, slide_12, slide_13, slide_14]:
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])