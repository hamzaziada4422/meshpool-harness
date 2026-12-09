import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()
TOT = 14

# ---- one dict of figures; every number below is formatted from it ----
F = dict(price=6.5, close=6.26, lo=5.55, hi=6.98, sh=1088.477273, shw=1003.256, ni=497.5, ebit=1081.4, mg=16.0,
         ncash=388, lines=550, bb=3500, rep=226, s0=34.1, s1=13.6, c0=25.3, c1=26.5, tgt=29.9, cap=9.99,
         rev=7650, ebitda=3000, deliv=13640)
F['eq'] = F['price'] * F['sh'] / 1000            # EUR bn
F['pe'] = F['eq'] * 1000 / F['ni']
F['eqw'] = F['price'] * F['shw'] / 1000
F['pew'] = F['eqw'] * 1000 / F['ni']
F['ey'] = F['ni'] / (F['eq'] * 1000) * 100
F['x_cash'] = F['eq'] * 1000 / F['ncash']
F['x_bb'] = F['eq'] * 1000 / F['bb']
F['st5'] = 0.05 * F['eq']; F['st10'] = 0.10 * F['eq']
F['cl'] = (F['ncash'] + F['lines']) / 1000
F['cl_pct'] = F['cl'] / F['eq'] * 100
F['head'] = F['cl'] - F['st10']
F['prem'] = {p: (F['price'] * (1 + p / 100), F['eq'] * (1 + p / 100), F['pe'] * (1 + p / 100)) for p in (0, 20, 30)}
F['p30'] = F['prem'][30][0]
F['p30_hi'] = (F['p30'] / F['hi'] - 1) * 100
F['p20_hi'] = (F['prem'][20][0] / F['hi'] - 1) * 100
F['plc'] = (F['price'] / F['close'] - 1) * 100
F['prev'] = F['ebit'] / (F['mg'] / 100)            # EUR m, derived
F['fmg'] = F['ebitda'] / F['rev'] * 100
F['pf'] = F['prev'] / (F['prev'] + F['rev']) * 100
F['oth'] = 100 - F['s1'] - F['c1']
F['gap'] = F['tgt'] - F['c1']
F['gap_sh'] = F['gap'] / 100 * F['sh']             # m shares
F['gap_eur'] = F['gap_sh'] * F['price']            # EUR m
FN = '{:.1f}'.format
EQ, PE = FN(F['eq']), '{:.0f}'.format(F['pe'])

def fr(title, src, n):
    return K.frame(prs, title, src, n, TOT)

def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.32, [text], size=12, color=K.GREY, bold=True)

def slide_01(prs, F):
    K.cover(prs, "Ferrari should partner with Pirelli, not buy it: a €%sbn bid before any premium buys little a contract cannot" % EQ,
            "Board paper for Ferrari's CEO and board, December 2026", footer='Ferrari N.V.')

def slide_02(prs, F):
    sl = fr("Walk away from a full acquisition and partner: a bid costs about €%sbn before any premium and buys no sourced synergy" % EQ,
            "Source: Pirelli annual report 2025; Ferrari Q1 2026 results (5 May 2026); Ferrari 2025 Form 20-F; Reuters via globalbankingandfinance.com, 17 Nov 2026; derived figures in footnotes", 2)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [("€%sbn" % EQ, "Equity at €%.1f a share" % F['price'], "6.5 x 1,088.5m shares, before premium"),
                                      ("%sx" % PE, "2025 net income multiple", "€497.5m net income, no premium"),
                                      ("%.0fx" % F['x_cash'], "Ferrari net industrial cash", "€388m at 31 Mar 2026"),
                                      ("€%.2f-%.2fbn" % (F['st5'], F['st10']), "A 5-10% stake instead", "at the €6.5 placement price")], h=1.3)
    K.bullets(sl, 0.4, 2.95, 7.6, 3.05, [
        "Multiple: Ferrari earns on mix, pricing and a delivery cap; Pirelli earned a %.1f%% adjusted EBIT margin in 2025" % F['mg'],
        "Control: Sinochem fell from %.1f%% to %.1f%%; Camfin holds %.1f%% and plans %.1f%%; golden power caps Sinochem votes" % (F['s0'], F['s1'], F['c1'], F['tgt']),
        "Price: no synergy is sized, so any premium (€%.2f at 30%%) transfers value to sellers" % F['p30'],
        "Access: Pirelli is exclusive F1, F2 and F3 supplier to end-2028, so a contract secures what Ferrari needs"],
        size=14, head="Why not buy")
    K.tb(sl, 8.3, 2.95, 4.6, 3.05, [[("Decision today", True, K.ACC)],
         "Approve a partnership mandate.", "Cap any stake at 10%% (about €%.2fbn)." % F['st10'],
         "Walk-away price €%.1f a share unless a synergy case is sourced." % F['price'],
         "Keep the €3.5bn buyback intact."], size=14, fill=K.LG, space=6)
    K.sowhat(sl, "So what: partner. Secure F1 and product access by contract and a small stake; do not pay for control.")

def slide_03(prs, F):
    sl = fr("Ferrari earns its multiple from mix, pricing and a deliberate delivery cap, which a volume tyre business does not share",
            "Source: Ferrari Q3 2026 call (4 Nov 2026) and guidance (3 Nov 2026); Ferrari 2025 Form 20-F and FY2025 results; Reuters, 8 Dec 2026; Pirelli annual report 2025", 3)
    rows = [["", "Ferrari", "Pirelli"],
            ["Earnings driver", "EBIT growth from mix and pricing (F80, 849 Testarossa, 12Cilindri)", "No pricing-power evidence in sources"],
            ["Volume policy", "%s deliveries in 2025, flat by design; below exclusivity cap (Dec 2026)" % format(F['deliv'], ','), "No cap; supplies the whole F1 grid"],
            ["Profit", "2026 guide: revenue about €7.65bn, adjusted EBITDA at least €3.00bn (%.1f%% margin)" % F['fmg'],
             "2025 adjusted EBIT €1,081.4m, %.1f%% margin; net income €497.5m" % F['mg']],
            ["Customer", "Clients seeking distinctive design and driving emotion", "Tyres for many OEMs and series"]]
    K.table(sl, 0.4, 1.45, 7.6, [1.5, 3.3, 2.8], rows, rowh=0.85, size=12, align_right_from=9)
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Pirelli revenue is about €%.1fbn (1,081.4 / 16.0%%, derived); Ferrari 2026 guide is €7.65bn" % (F['prev'] / 1000),
        "Consolidating adds tyres at about %.0f%% of combined revenue (mixed years, illustrative)" % F['pf'],
        "Bases differ: Ferrari EBITDA margin against Pirelli EBIT margin; Ferrari EBIT is not in the sources",
        "Dilution of the multiple is a risk, not a measured loss: the board should require a margin and multiple bridge before any bid"],
        size=14, head="What it means")
    K.sowhat(sl, "So what: investors pay for scarcity; a business of near-equal revenue at a lower margin would change what they pay for.")

def slide_04(prs, F):
    sl = fr("Owning the sole F1 supplier would put Ferrari in conflict with every rival team, the FIA and Formula 1",
            "Source: formula1.com and fia.com, 11 Jun 2026", 4)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [("2011", "Sole F1 tyre supplier since", "every team runs Pirelli"),
                                      ("2028", "Exclusive supplier to end of", "F1, F2, F3 and F1 Academy"),
                                      ("3 series", "F1, F2 and F3", "one supplier across the ladder")], h=1.3)
    rows = [["Stakeholder", "Exposure if Ferrari owns Pirelli", "Sourced?"],
            ["Rival F1 teams", "Run tyres owned by a competitor, so neutrality is questioned", "Fact base: all teams use Pirelli"],
            ["FIA and Formula 1", "Contract to 2028 is with a neutral supplier; ownership by one team changes the premise", "Contract terms sourced; reaction is judgment"],
            ["Rival OEMs", "Could move volume away from a Ferrari-owned supplier", "Pirelli OEM contracts not found; to request"]]
    K.table(sl, 0.4, 2.95, 12.5, [2.4, 6.4, 3.7], rows, rowh=0.6, size=13, align_right_from=9)
    K.sowhat(sl, "So what: ownership would risk the neutrality that makes Pirelli the F1 supplier; a contract gives access without that conflict.")

def slide_05(prs, F):
    sl = fr("Sinochem has fallen from %.1f%% to %.1f%% and Camfin holds about %.1f%% heading for %.1f%%, so a bid needs Camfin" % (F['s0'], F['s1'], F['c1'], F['tgt']),
            "Source: Reuters via globalbankingandfinance.com, 17 Nov 2026; camfin.it (23 Sep 2026); iux24.com (15 Jan 2026); Camfin release, 23 Jan 2026. Derived: 29.9 - 26.5 = 3.4 points x 1,088.5m shares x €6.5", 5)
    sub(sl, 0.4, 1.45, 7.4, "Share of Pirelli capital, %, January 2026 and latest")
    K.chart(sl, 0.4, 1.8, 7.4, 4.2, ["Sinochem", "Camfin"], [("Jan 2026", [F['s0'], F['c0']]), ("Latest (Sep-Nov 2026)", [F['s1'], F['c1']])],
            colors=[K.MG, K.ACC], fmt='0.0', legend=True)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Sinochem is expected to sell the rest through further placements (Equita)",
        "Other holders are about %.1f%% (residual, not itemised): the market is the only other seller" % F['oth'],
        "Camfin needs %.1f points to reach %.1f%%: about %.0fm shares, €%.0fm at €6.5 (derived)" % (F['gap'], F['tgt'], F['gap_sh'], F['gap_eur']),
        "Camfin ended its Sinochem pact because governance must meet US requirements"],
        size=14, head="What the register means")
    K.sowhat(sl, "So what: approach Camfin first; if it passes %.1f%% or a strategic buyer takes Sinochem's shares, Ferrari's window closes." % F['tgt'])

def slide_06(prs, F):
    sl = fr("Golden power caps Sinochem's votes above %.2f%% and treats tyre sensor data as critical, so a Ferrari bid faces state review" % F['cap'],
            "Source: Pirelli annual report 2025 (decree of 9 Apr 2026); Camfin release, 23 Jan 2026; AP, 7 Nov 2024; businessday.co.za, 12 Apr 2026; Reuters via globalbankingandfinance.com, 17 Nov 2026", 6)
    items = [("16 Jun 2023", "First golden power decree on the Camfin-Sinochem pact"),
             ("7 Nov 2024", "Procedure opened for possible breach of governance"),
             ("23 Jan 2026", "Camfin will not renew the pact"),
             ("9 Apr 2026", "Cabinet decree; Pirelli told 10 Apr"),
             ("Nov 2026", "Caps apply while Sinochem exceeds %.2f%%" % F['cap'])]
    if K.library(sl, 'timeline_roadmap', items, box=(0.4, 1.45, 12.5, 2.2)) is None:
        K.chevrons(sl, 0.4, 1.45, 12.5, items)
    K.bullets(sl, 0.4, 3.95, 12.5, 2.0, [
        "Sinochem nominees: at most three of fifteen board seats, none as chair or chief executive, while its stake exceeds %.2f%%" % F['cap'],
        "The government cites tyre sensors that collect road, geolocation and infrastructure data as critical technology of national strategic importance",
        "Outcome and timing of golden power and antitrust review for a Ferrari bid are not sourced; conditions or a veto are possible"],
        size=14, head="What a bidder faces")
    K.sowhat(sl, "So what: any bid needs state clearance on top of Camfin; set no timetable and no price until the review path is advised.")

def slide_07(prs, F):
    sl = fr("Pirelli's equity is worth about €%sbn at the €%.1f placement price, %s times 2025 net income, before any premium" % (EQ, F['price'], PE),
            "Source: Reuters via globalbankingandfinance.com, 17 Nov 2026 (placement); Pirelli annual report 2025 (net income €497.5m; weighted shares 1,003.3m); share count 1,088.5m from companiesmarketcap.com, to verify against the filing. Derived: price x shares; equity / net income", 7)
    rows = [["Premium to €6.5", "Price, €", "Equity, €bn", "Equity / 2025 net income, x"]]
    for p in (0, 20, 30):
        pr, eq, pe = F['prem'][p]
        rows.append(["%d%%" % p, "%.2f" % pr, "%.1f" % eq, "%.1f" % pe])
    K.table(sl, 0.4, 1.45, 7.4, [2.0, 1.4, 1.8, 2.2], rows, rowh=0.7, size=14, hl={1}, align_right_from=1)
    K.tb(sl, 0.4, 4.45, 7.4, 1.5, [[("Share count check", True, K.NAVY)],
         "At the filing's 2025 weighted average of 1,003.3m shares, equity is €%.1fbn and %.1fx; the 1,088.5m aggregator count gives €%sbn. Use the lower-confidence count only until Pirelli's filing is confirmed." % (F['eqw'], F['pew'], EQ)], size=14, fill=K.LG)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "€6.5 is the price Sinochem's buyers just paid: it is %.1f%% above the €6.26 close of 7 Dec 2026" % F['plc'],
        "Net income of €497.5m against €%sbn is an earnings yield of %.1f%%" % (EQ, F['ey']),
        "Quotes are labelled in dollars for a Milan listing; treated here as euros, to confirm",
        "A DCF is not built: Pirelli forecasts are not in the sources, so market value is the reference"],
        size=14, head="How to read it")
    K.sowhat(sl, "So what: €%.1f a share is the standalone reference; every point of premium is paid for with no sourced synergy." % F['price'])

def slide_08(prs, F):
    sl = fr("The market already clears near €%.1f, so an illustrative 30%% premium of €%.2f would sit %.0f%% above the 52-week high" % (F['price'], F['p30'], F['p30_hi']),
            "Source: Yahoo Finance PIRC.MI closes to 7 Dec 2026 (labelled $, treated as €); Reuters via globalbankingandfinance.com, 17 Nov 2026. Premium rows are illustrative, derived from €6.5", 8)
    sub(sl, 0.4, 1.45, 7.4, "Pirelli value per share, € (line marks €%.2f close, 7 Dec 2026)" % F['close'])
    K.football_field(sl, 0.4, 1.8, 7.4, 4.2, [("52-week closing range", F['lo'], F['hi']),
                                             ("Close to placement price", F['close'], F['price']),
                                             ("Placement +20% to +30%", F['price'] * 1.2, F['p30'])], mark=F['close'])
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "A 20%% premium (€%.2f) is already %.0f%% above the 52-week high" % (F['prem'][20][0], F['p20_hi']),
        "Further Sinochem placements will keep blocks coming at market prices",
        "Peer multiples and dated tyre precedents are not in the sourced facts; an adviser must supply them before any bid",
        "Walk-away: €%.1f until a synergy case is sourced" % F['price']],
        size=14, head="What it means")
    K.sowhat(sl, "So what: buy exposure in placed blocks at market prices rather than bid a premium that no synergy funds.")

def slide_09(prs, F):
    sl = fr("A €%sbn bid is %.0f times Ferrari's €388m net industrial cash and twice the €3.5bn buyback, so it needs debt or shares" % (EQ, F['x_cash']),
            "Source: Ferrari Q1 2026 results (5 May 2026); Ferrari 2025 Form 20-F (credit lines at 31 Dec 2025; buyback). Derived: 7.1 / 0.388 = %.0fx; 7.1 / 3.5 = %.1fx" % (F['x_cash'], F['x_bb']), 9)
    sub(sl, 0.4, 1.45, 7.4, "€bn; balances and a multi-year programme at different dates")
    K.chart(sl, 0.4, 1.8, 7.4, 4.2, ["Bid equity value, no premium", "Buyback programme 2026-30", "Undrawn credit lines (Dec 2025)", "Net industrial cash (Mar 2026)"],
            [("€bn", [round(F['eq'], 1), 3.5, 0.55, 0.39])], fmt='0.00', horizontal=True, point_colors=[K.ACC, K.MG, K.MG, K.MG])
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Cash plus lines is €%.2fbn, %.0f%% of the bid" % (F['cl'], F['cl_pct']),
        "Net cash is after €226m of repurchases in the quarter to March 2026",
        "The buyback is a ceiling to 2030, not cash on hand; a bid competes with it for the same cash flow",
        "A 30%% premium lifts the bill to €%.1fbn" % F['prem'][30][1]],
        size=14, head="What it means")
    K.sowhat(sl, "So what: full acquisition cannot come from cash; it means new debt or shares, which undercut the buyback.")

def slide_10(prs, F):
    sl = fr("Funding by shares would dilute Exor and Piero Ferrari, and part of free cash flow may reverse",
            "Source: Ferrari 2025 Form 20-F; Ferrari Q1 2026 results; Ferrari Q3 2026 call, 4 Nov 2026", 10)
    rows = [["Constraint", "Evidence", "Effect on a bid"],
            ["Cash and lines", "Net industrial cash €388m (31 Mar 2026); undrawn lines €550m (31 Dec 2025)", "Covers %.0f%% of €%sbn" % (F['cl_pct'], EQ)],
            ["Buyback", "About €3.5bn planned 2026-2030; first tranche up to €250m", "Debt funding weakens the per-share return it targets"],
            ["Free cash flow quality", "Industrial free cash flow helped by customer advance collections", "May reverse; do not size a bid on it"],
            ["Shareholders", "Exor and Piero Ferrari agreement, amended for Trust Piero Ferrari", "Share funding dilutes both and offsets buyback"],
            ["Luce", "First full electric model; no sourced volume, margin or capex", "Future capital needs unquantified"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.5, 5.6, 4.4], rows, rowh=0.7, size=13, align_right_from=9)
    K.sowhat(sl, "So what: fund any stake from existing cash flow, keep the buyback whole and issue no shares.")

def slide_11(prs, F):
    sl = fr("A supply and development agreement plus a 5-10%% stake of €%.2f-%.2fbn beats full purchase on cost, control risk and neutrality" % (F['st5'], F['st10']),
            "Source: derived from placement price €6.5 (Reuters, 17 Nov 2026) and 1,088.5m shares; Ferrari Q1 2026 results; Ferrari 2025 Form 20-F; formula1.com, 11 Jun 2026", 11)
    rows = [["Option", "Cost at €6.5", "Control", "Neutrality risk", "Verdict"],
            ["Full acquisition", "€%sbn; €%.1f-%.1fbn at 20-30%% premium" % (EQ, F['prem'][20][1], F['prem'][30][1]), "Full, needs Camfin and state", "High", "Walk away"],
            ["Minority stake 5-10%", "€%.2f-%.2fbn" % (F['st5'], F['st10']), "None; influence beside Camfin", "Low", "Optional, capped"],
            ["Joint venture", "No sourced structure or cost", "Shared, undefined", "Medium", "Not pursued"],
            ["Supply and development agreement", "No sourced cost; terms to negotiate", "Contractual priority", "Low", "Recommended"],
            ["Do nothing", "Nil", "None after 2028", "None", "Fallback"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.9, 3.4, 2.9, 1.6, 1.7], rows, rowh=0.55, size=13, hl={4}, align_right_from=9)
    K.bullets(sl, 0.4, 4.95, 12.5, 1.05, [
        "A 10%% stake (€%.2fbn) exceeds net cash of €0.39bn but fits cash plus lines of €%.2fbn, headroom €%.2fbn" % (F['st10'], F['cl'], F['head']),
        "Neutrality ratings are judgment, not sourced"], size=14)
    K.sowhat(sl, "So what: the contract is the product; the stake is an option that buys a voice at one tenth of the bid.")

def slide_12(prs, F):
    sl = fr("Pirelli's F1, F2 and F3 exclusivity runs to end-2028, giving Ferrari about two years to agree priority development",
            "Source: formula1.com and fia.com, 11 Jun 2026", 12)
    K.chevrons(sl, 0.4, 1.45, 12.5, [("2011", "Sole F1 tyre supplier"), ("2023", "Contract signed for 2025-27 with one-year option"),
                                      ("Jun 2026", "FIA exercises option"), ("End-2028", "Exclusivity to F1, F2, F3 ends")])
    K.bullets(sl, 0.4, 3.35, 7.6, 2.65, [
        "F1 and product access is already secured by contract to end-2028",
        "Ownership adds neutrality conflict; a development agreement does not",
        "Ask for priority testing and supply for Ferrari road and race programmes, multi-year"],
        size=14, head="What the contract gives")
    K.tb(sl, 8.3, 3.35, 4.6, 2.65, [[("To request in negotiation", True, K.ACC)],
         "Pirelli's revenue share from Ferrari", "OEM contract expiries", "Terms beyond 2028"], size=14, fill=K.LG, space=6)
    K.sowhat(sl, "So what: negotiate now, while exclusivity gives Pirelli a reason to extend; the sourced gaps are requests, not assumptions.")

def slide_13(prs, F):
    sl = fr("The main risk to partnering is a rival buyer or Camfin passing %.1f%%, and the board has a trigger for each" % F['tgt'],
            "Source: camfin.it (23 Sep 2026); Reuters via globalbankingandfinance.com, 17 Nov 2026; Pirelli annual report 2025; Ferrari Q3 2026 call. Ratings are judgment: High = already in motion in sourced events", 13)
    rows = [["#", "Risk", "Evidence", "Mitigation and trigger", "Rating"],
            ["1", "Rival buyer or Camfin passes %.1f%%" % F['tgt'], "Camfin %.1f%%; Sinochem %.1f%%, selling" % (F['c1'], F['s1']), "Open Camfin talks first; buy placed blocks", "High"],
            ["2", "Golden power conditions or veto", "Decree 9 Apr 2026; sensors critical", "No bid without clearance", "High"],
            ["3", "Advance collections reverse", "Q3 2026 call", "Size stake on cash flow net of them", "Medium"],
            ["4", "Rival distrust of Ferrari-owned Pirelli", "Supplies whole F1 grid", "Avoided by not buying control", "Medium"]]
    K.table(sl, 0.4, 1.45, 12.5, [0.5, 3.4, 3.4, 3.9, 1.3], rows, rowh=0.8, size=13, hl={1}, align_right_from=9)
    K.sowhat(sl, "So what: partnering needs speed, not capital: a stake and an agreement before Camfin reaches %.1f%%." % F['tgt'])

def slide_14(prs, F):
    sl = fr("Approve a partnership mandate with a 10%% stake ceiling and a €%.1f walk-away, keeping the €3.5bn buyback intact" % F['price'],
            "Source: derived from placement price €6.5 and 1,088.5m shares (Reuters, 17 Nov 2026); Ferrari 2025 Form 20-F (buyback); Camfin; Pirelli annual report 2025", 14)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [("≤10%", "Stake ceiling", "about €%.2fbn at €6.5" % F['st10']),
                                      ("€%.1f" % F['price'], "Walk-away price per share", "unless a synergy case is sourced"),
                                      ("€3.5bn", "Buyback kept whole", "2026-2030, about"),
                                      ("2028", "Exclusivity expires", "end of season")], h=1.3)
    rows = [["Gate", "Test", "Current value", "Default if not passed"],
            ["1 Stake", "At most 10%, from cash flow", "€%.2fbn vs cash plus lines €%.2fbn" % (F['st10'], F['cl']), "No stake"],
            ["2 Price", "No bid above €%.1f without sourced synergy" % F['price'], "Synergy: none sized", "Walk away"],
            ["3 Control", "Camfin agreement and golden power clearance", "Camfin %.1f%%; review open" % F['c1'], "No bid"],
            ["4 Contract", "Priority development agreement before Camfin nears %.1f%%" % F['tgt'], "Exclusivity to end-2028", "Stay on contract and buyback"]]
    K.table(sl, 0.4, 2.95, 12.5, [1.6, 4.9, 3.7, 2.3], rows, rowh=0.55, size=13, align_right_from=9)
    K.sowhat(sl, "So what: one motion today; no owners or dates are set here because the sources give none.")

for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07,
          slide_08, slide_09, slide_10, slide_11, slide_12, slide_13, slide_14):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])