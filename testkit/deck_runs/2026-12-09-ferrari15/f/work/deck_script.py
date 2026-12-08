import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

# ---- figures (one value per quantity; all from the facts) ----
F = dict(
    ebitda_new=3.00, ebitda_old=2.97, m_new=39.2, m_old=39.0,
    eps_new=9.85, eps_old=9.68, eps_cons=9.86,
    fcf_new=1.65, fcf_old=1.55, ebit_new=2.285, ebit_old=2.26,
    em_new=29.8, em_old=29.5, rev=7.65,
    nic=219, nid_jun=-131, buyback=173, q3fcf=567,
    race=410.25, race_lo=314.63, race_hi=436.54, beta=0.82,
    pir=6.26, pir_lo=5.55, pir_hi=6.98,
    gt_cash=735, gt_fee=105, defl=3.3,
)
F['swing'] = F['nic'] - F['nid_jun']                              # 350
F['race_range'] = (F['race_hi'] / F['race_lo'] - 1) * 100         # 38.7
F['race_up'] = (F['race'] / F['race_lo'] - 1) * 100               # 30.4
F['race_dn'] = (1 - F['race'] / F['race_hi']) * 100               # 6.0
F['pir_range'] = (F['pir_hi'] / F['pir_lo'] - 1) * 100            # 25.8
F['pir_up'] = (F['pir'] / F['pir_lo'] - 1) * 100
F['pir_dn'] = (1 - F['pir'] / F['pir_hi']) * 100
F['gt_total'] = F['gt_cash'] + F['gt_fee']                        # 840
F['ebitda_step'] = (F['ebitda_new'] / F['ebitda_old'] - 1) * 100
F['eps_step'] = (F['eps_new'] / F['eps_old'] - 1) * 100
F['rev_check'] = F['ebitda_new'] / (F['m_new'] / 100)             # 7.65 ties to revenue guide

TOTAL = 14
SRC_Q3 = "Ferrari Q3 2026 results release, ferrari.com, 3 Nov 2026"
SRC_G = "Ferrari 2026 guidance upgrade, Yahoo Finance and quidmetrics, 3 Nov 2026"
SRC_MKT = "Yahoo Finance daily closes, RACE to 8 Dec 2026, PIRC.MI to 7 Dec 2026"
SRC_IT = "Reuters reports of 6 and 15 Jan 2026; Pirelli board determination, April 2025"

def fr(prs, title, src, n):
    return K.frame(prs, title, src, n, TOTAL)

def sub(sl, text, x=0.4, y=1.4, w=7.4):
    K.tb(sl, x, y, w, 0.35, text, size=14, color=K.NAVY, bold=True)

# 1 cover
def slide_01(prs, F):
    K.cover(prs, "Ferrari should partner with Pirelli, not buy it: a supply and development agreement keeps the %.1f%% margin and the balance sheet intact" % F['m_new'],
            "Board paper for the CEO | December 2026", footer="Strictly private and confidential")

# 2 answer
def slide_02(prs, F):
    sl = fr(prs, "Partner with Pirelli through a supply and development agreement; do not acquire, because control adds little to a %.1f%%-margin franchise" % F['m_new'],
            "Source: " + SRC_G + "; " + SRC_Q3 + "; Pirelli F1 contract per Wikipedia (secondary)", 2)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("%.1f%%" % F['m_new'], "2026 guided adjusted EBITDA margin", "at least; EBITDA at least EUR %.2fbn" % F['ebitda_new']),
        ("EUR %.2f" % F['eps_new'], "2026 guided adjusted EPS", "at least; the hurdle for any share issue"),
        ("EUR %dm" % F['nic'], "Net industrial cash, 30 Sep 2026", "after EUR %dm of buybacks" % F['buyback']),
        ("After 2027", "Pirelli F1 supply deal ends", "tender window for the agreement")], h=1.3)
    K.bullets(sl, 0.4, 2.95, 12.5, 3.05, [
        "Value rests on scarcity: EUR %.2fbn EBITDA on restrained volume. Pirelli's margin is not in our sources, so the burden of proof sits with a deal" % F['ebitda_new'],
        "Rome sets the timetable: Italy has reviewed Pirelli's Chinese shareholder since Nov 2024; no Pirelli share count or net debt is in our sources, so no bid price is authorised",
        "Control puts Ferrari's rivals and the whole F1 grid in the position of buying from a competitor; an agreement keeps the supplier neutral",
        "Decision: open agreement talks before the 2027 tender; revisit control only if three gates pass (page 13)"], size=14, head="Why partner")
    K.sowhat(sl, "So what: sign the agreement, hold net industrial cash at EUR %dm, and default to no bid." % F['nic'])

# 3 guidance
def slide_03(prs, F):
    sl = fr(prs, "Ferrari keeps raising guidance on restrained volume: %.1f%% EBITDA margin and EUR %.2f EPS leave a tyre maker little to add" % (F['m_new'], F['eps_new']),
            "Source: " + SRC_G, 3)
    sub(sl, "Guided 2026 margins, % of revenue (prior vs current guidance)")
    K.chart(sl, 0.4, 1.8, 6.6, 4.1, ["Adjusted EBITDA margin", "Adjusted EBIT margin"],
            [("Prior guidance", [F['m_old'], F['em_old']]), ("Current guidance", [F['m_new'], F['em_new']])],
            colors=[K.MG, K.ACC], fmt='0.0', legend=True)
    K.table(sl, 7.3, 1.8, 5.6, [2.2, 1.1, 1.1, 1.2], [
        ["2026 guidance", "Prior", "Now", "Change"],
        ["EBITDA, EUR bn", "%.2f" % F['ebitda_old'], "%.2f" % F['ebitda_new'], "+%.1f%%" % F['ebitda_step']],
        ["EPS, EUR", "%.2f" % F['eps_old'], "%.2f" % F['eps_new'], "+%.1f%%" % F['eps_step']],
        ["Ind. FCF, EUR bn", "%.2f" % F['fcf_old'], "%.2f" % F['fcf_new'], "+%.2f" % (F['fcf_new'] - F['fcf_old'])],
        ["Revenue, EUR bn", "7.60", "%.2f" % F['rev'], "+0.05"]], rowh=0.5, size=14, hl={0}, align_right_from=1)
    K.tb(sl, 7.3, 4.45, 5.6, 1.5, ["EPS guide sits a touch below the EUR %.2f consensus." % F['eps_cons'],
         "EUR %.2fbn / %.1f%% = EUR %.2fbn, tying to the revenue guide." % (F['ebitda_new'], F['m_new'], F['rev_check'])], size=14)
    K.sowhat(sl, "So what: every step comes from mix and price, so any acquired asset must clear %.1f%% or it dilutes." % F['m_new'])

# 4 drivers
def slide_04(prs, F):
    sl = fr(prs, "Profit comes from mix, pricing and personalisation on restrained volume, so owning a tyre supplier does not touch the drivers",
            "Source: untaylored.com business model review, 1 Mar 2026; Reuters and marketscreener, 8 Dec 2026; studocu case study, 28 Jun 2025 (secondary)", 4)
    K.table(sl, 0.4, 1.45, 12.5, [2.6, 5.4, 4.5], [
        ["Driver of Ferrari's profit", "Evidence", "Does a tyre maker change it?"],
        ["Volume held back", "Deliveries up only %.1f%% in 2023; CEO says deliveries remain below the exclusivity cap" % F['defl'], "No: adds volume, not scarcity"],
        ["Mix and pricing", "Target mid-single-digit volume growth to 2026, revenue growth from mix and pricing", "No: Ferrari sets price, not Pirelli"],
        ["Personalisation", "Q3 2026 growth sustained by strong mix and personalisation (company release)", "No: a brand lever"],
        ["Fewer cars, higher margin", "Sells far fewer cars than mass-market rivals at higher profitability", "Risk: tyre margin untested against %.1f%%" % F['m_new']]],
        rowh=0.85, size=14, hl={4}, align_right_from=9)
    K.sowhat(sl, "So what: none of the four drivers is a component cost, so control of tyres adds no multiple.")

# 5 Italy timeline
def slide_05(prs, F):
    sl = fr(prs, "Italy has reviewed Pirelli's Chinese shareholder three times since November 2024, so golden power, not Ferrari, sets the timetable",
            "Source: " + SRC_IT + "; Italian government position as reported (secondary)", 5)
    items = [("Nov 2024", "Italy opens investigation into Sinochem over strategic-asset rules"),
             ("Apr 2025", "Pirelli board determines Sinochem's control has ended"),
             ("6 Jan 2026", "Italy weighs options to curb Chinese sway"),
             ("15 Jan 2026", "Fresh golden power scrutiny as Sinochem and Camfin prepare to end their pact")]
    if not K.library(sl, "timeline_roadmap", items, box=(0.4, 1.45, 8.0, 4.5)):
        K.chevrons(sl, 0.4, 1.6, 8.0, items)
    K.bullets(sl, 8.7, 1.45, 4.2, 4.5, [
        "Italy aims to make Sinochem a passive investor, citing US sales risk",
        "A buyer that Rome welcomes is possible, but terms and timing are Rome's",
        "Cadence: four events in 14 months, none set by Ferrari"], size=14, head="What it means")
    K.sowhat(sl, "So what: do not commit capital on a timetable the government controls.")

# 6 capacity
def slide_06(prs, F):
    sl = fr(prs, "Ferrari's EUR %dm of net industrial cash cannot fund a control bid: any full purchase needs new debt or shares" % F['nic'],
            "Source: " + SRC_Q3 + "; " + SRC_G + "; Pirelli quote per Yahoo Finance, 7 Dec 2026", 6)
    sub(sl, "Net industrial cash (+) or debt (-), EUR m, period end", w=6.0)
    K.chart(sl, 0.4, 1.8, 6.0, 4.1, ["30 Jun 2026", "30 Sep 2026"], [("Net industrial cash", [F['nid_jun'], F['nic']])],
            colors=[K.NAVY], fmt='#,##0', point_colors=[K.MG, K.ACC], legend=False)
    K.bullets(sl, 6.7, 1.45, 6.2, 4.5, [
        "A EUR %dm swing in one quarter, after EUR %dm of buybacks and EUR %dm of Q3 industrial FCF" % (F['swing'], F['buyback'], F['q3fcf']),
        "2026 industrial FCF guided up to EUR %.2fbn, so a bid is funded by flow, not stock of cash" % F['fcf_new'],
        "Pirelli quote $%.2f (Milan listing, 7 Dec 2026), range $%.2f to $%.2f; no FX rate is given, so no euro equity value is built" % (F['pir'], F['pir_lo'], F['pir_hi']),
        "Missing for a price: Pirelli share count, net debt, EBITDA, from Pirelli's own filings",
        "Dividends remain subject to distributable reserves and legal limits"], size=14, head="Capacity and gaps")
    K.sowhat(sl, "So what: no price can be authorised until Pirelli's filings give a reconciled standalone value.")

# 7 options
def slide_07(prs, F):
    sl = fr(prs, "An expanded supply and development agreement scores highest of four routes: it alone adds no capital, rival-customer or political exposure",
            "Source: Ferrari Q3 2026 release; guidance upgrade 3 Nov 2026; Reuters, Jan 2026. Ratings are our judgement on those facts", 7)
    K.table(sl, 0.4, 1.45, 12.5, [2.5, 2.2, 2.6, 2.6, 2.6], [
        ["Route", "Control", "Capital and margin", "Rival customers", "Political exposure"],
        ["Full acquisition", "Highest", "Highest; dilution vs %.1f%% untested" % F['m_new'], "Highest", "Highest: golden power"],
        ["Minority stake", "None", "Cost without control", "Medium", "Still reviewed by Rome"],
        ["Joint venture", "Shared", "Medium; simpler than a purchase", "Medium", "Still exposed to review"],
        ["Supply and development agreement", "Contractual", "No capital; EUR %dm cash kept, margin unchanged" % F['nic'], "Neutral to F1 grid", "Lowest"]],
        rowh=0.85, size=14, hl={4}, align_right_from=9)
    K.sowhat(sl, "Recommended: the agreement; add a small stake or board seat only if the contract requires it.")

# 8 walk-away
def slide_08(prs, F):
    sl = fr(prs, "The walk-away price is standalone value plus a share of proven synergies; synergy has not yet been sized, so no premium is authorised",
            "Source: Yahoo Finance, PIRC.MI 7 Dec 2026; Goodyear 10-Q for period ended 31 Mar 2025 (SEC, filed 8 May 2025)", 8)
    K.table(sl, 0.4, 1.45, 12.5, [2.6, 4.6, 3.0, 2.3], [
        ["Method", "Input and value", "Source", "Status"],
        ["Undisturbed quote", "$%.2f, 7 Dec 2026; 52-week $%.2f to $%.2f (+%.1f%% off low, -%.1f%% off high)" % (F['pir'], F['pir_lo'], F['pir_hi'], F['pir_up'], F['pir_dn']), "Yahoo Finance", "Reference only"],
        ["Precedent: Dunlop brand sale", "$%dm cash + $%dm fee = $%dm; a brand carve-out, not control" % (F['gt_cash'], F['gt_fee'], F['gt_total']), "Goodyear 10-Q", "Loose precedent"],
        ["Margin hurdle", "Blend must stay at least %.1f%%" % F['m_new'], "Ferrari guidance", "Test set"],
        ["Standalone DCF and comps", "Share count, net debt, EBITDA, Michelin, Continental, Bridgestone multiples", "Pirelli and peer filings", "Not yet sized"],
        ["Synergy per share", "Priced against the premium over $%.2f" % F['pir'], "To be built", "Not yet sized"]],
        rowh=0.72, size=14, hl={0}, align_right_from=9)
    K.sowhat(sl, "So what: walk away above standalone value plus the share of synergies shown, measured against the $%.2f undisturbed quote." % F['pir'])

# 9 risks
def slide_09(prs, F):
    sl = fr(prs, "A bid carries four risks the agreement avoids; the agreement's own main risk is Pirelli refusing exclusive terms",
            "Source: Reuters, Jan 2026; Yahoo Finance, 8 Dec 2026; Seeking Alpha, 11 Sep 2026; Reuters, 8 Dec 2026. Ratings are judgement", 9)
    K.table(sl, 0.4, 1.45, 12.5, [0.6, 3.6, 2.2, 1.3, 1.3, 3.5], [
        ["#", "Risk", "Route", "Likelihood", "Impact", "Mitigation or evidence"],
        ["1", "Pirelli declines exclusive terms", "Agreement", "Medium", "Medium", "Contract length; 2027 tender timing"],
        ["2", "Rome's review recurs, rival bidder or state shapes outcome", "Bid", "High", "High", "Reviewed again Jan 2026"],
        ["3", "Share-funded bid priced in a %.0f%% range: $%.2f to $%.2f" % (F['race_range'], F['race_lo'], F['race_hi']), "Bid", "High", "Medium", "Cash or agreement instead"],
        ["4", "2026 scrutiny: Sep downgrade, launch colour error", "Bid", "Medium", "Medium", "No deal in a weak narrative"],
        ["5", "Rival teams and OEMs distrust a Ferrari-owned supplier", "Bid", "High", "High", "Agreement keeps neutrality"]],
        rowh=0.72, size=14, hl={1}, align_right_from=9)
    K.sowhat(sl, "So what: the agreement's top risk is a refusal, which costs time; the bid's risks cost capital and customers.")

# 10 path to control
def slide_10(prs, F):
    sl = fr(prs, "Control would run through three gatekeepers, Sinochem, Camfin and Rome, none of whom Ferrari can time",
            "Source: " + SRC_IT + "; Wikipedia Pirelli entry for Marco Polo International Italy holding (secondary)", 10)
    steps = [("Sinochem sells", "Holds Pirelli via Marco Polo International Italy; control declared ended Apr 2025"),
             ("Camfin and the pact", "Pact with Sinochem being ended, Jan 2026; lock-up and pre-emption terms unread"),
             ("Rome approves", "Investigation Nov 2024; scrutiny Jan 2026; antitrust timing not sourced")]
    if not K.library(sl, "process_flow", steps, box=(0.4, 1.45, 8.2, 4.5)):
        K.chevrons(sl, 0.4, 1.6, 8.2, steps)
    K.bullets(sl, 8.9, 1.45, 4.0, 4.5, [
        "Sellers are two holders and the market; Ferrari is a third bidder at best",
        "Terms are unknown until the filings are read",
        "Sequence is set by each gate, not by Ferrari"], size=14, head="What it means")
    K.sowhat(sl, "So what: read the lock-up and pre-emption filings before any approach; commit no capital until then.")

# 11 share price
def slide_11(prs, F):
    sl = fr(prs, "A share-funded bid would price Ferrari stock inside a %.0f%% trading range, so shareholder dilution swings with the day" % F['race_range'],
            "Source: " + SRC_MKT + "; Ferrari guidance, 3 Nov 2026", 11)
    sub(sl, "Ferrari (RACE) closing price, $, 52 weeks to 8 Dec 2026", w=6.5)
    K.chart(sl, 0.4, 1.8, 6.5, 4.1, ["52-week low", "Close 8 Dec", "52-week high"], [("RACE", [F['race_lo'], F['race'], F['race_hi']])],
            colors=[K.NAVY], fmt='0.00', point_colors=[K.MG, K.ACC, K.MG], legend=False)
    K.bullets(sl, 7.2, 1.45, 5.7, 4.5, [
        "High is %.1f%% above low; the close is %.1f%% above the low and %.1f%% below the high" % (F['race_range'], F['race_up'], F['race_dn']),
        "Beta %.2f against the S&P 500 (2 years weekly): the stock is not the volatile part, the entry price is" % F['beta'],
        "Every share issued is measured against 2026 EPS of at least EUR %.2f; a $%.0f swing changes shares issued per dollar paid by %.0f%%" % (F['eps_new'], F['race_hi'] - F['race_lo'], F['race_range']),
        "Cash alternative is capped by EUR %dm net industrial cash" % F['nic']], size=14, head="What it means")
    K.sowhat(sl, "So what: a stock deal hands Pirelli's holders a moving price; the agreement issues no shares.")

# 12 agreement terms
def slide_12(prs, F):
    sl = fr(prs, "The agreement can lock in tyre performance and product exclusivity without touching the margin or the balance sheet",
            "Source: Ferrari Q3 2026 release; guidance 3 Nov 2026; Pirelli F1 contract end per Wikipedia (secondary)", 12)
    K.table(sl, 0.4, 1.45, 12.5, [3.2, 5.0, 4.3], [
        ["Term to negotiate", "What it secures", "Effect on Ferrari"],
        ["Multi-year development contract", "Co-development for road cars and racing", "No acquisition debt; cash stays EUR %dm" % F['nic']],
        ["Exclusivity on named products", "Ferrari-specific tyres", "Margin hurdle of %.1f%% unaffected" % F['m_new']],
        ["Signed in the 2027 tender window", "Pirelli's F1 deal ends after 2027", "Neutral to the F1 grid"],
        ["Small stake or board seat, only if required", "Governance over the contract", "Sized only after filings are read"]],
        rowh=0.85, size=14, hl={0}, align_right_from=9)
    K.sowhat(sl, "So what: capture the performance benefit by contract; the price of control is not paid.")

# 13 gates
def slide_13(prs, F):
    sl = fr(prs, "Control is worth revisiting only if three tests pass: no margin dilution below %.1f%%, priced synergy above the premium, neutral customers" % F['m_new'],
            "Source: Ferrari guidance 3 Nov 2026; Yahoo Finance PIRC.MI 7 Dec 2026; Pirelli F1 contract per Wikipedia (secondary)", 13)
    K.table(sl, 0.4, 1.45, 12.5, [2.4, 3.9, 3.4, 2.8], [
        ["Gate", "Test and threshold", "Current value", "Tested before"],
        ["1 Margin", "Pro forma EBITDA margin at least %.1f%%" % F['m_new'], "Pirelli margin not yet sourced", "Any approach"],
        ["2 Price", "Synergy per share above premium over $%.2f undisturbed" % F['pir'], "Synergy not yet sized", "Any approach"],
        ["3 Customers", "No F1 or OEM supply volume at risk through the 2027 season", "Pirelli sole F1 supplier since 2011", "2027 tender"],
        ["Funding", "Deal fits EUR %dm net industrial cash plus FCF to EUR %.2fbn" % (F['nic'], F['fcf_new']), "Not tested", "Any approach"]],
        rowh=0.8, size=14, hl={0}, align_right_from=9)
    K.tb(sl, 0.4, 5.15, 12.5, 0.8, "Owner for each gate to be named by the CEO; gate data comes from Pirelli's and Ferrari's own filings.", size=14)
    K.sowhat(sl, "So what: one gate list governs every page; failing any gate means no bid.")

# 14 close
def slide_14(prs, F):
    sl = fr(prs, "Open agreement talks before the 2027 F1 tender, with a default of no bid unless all three gates pass",
            "Source: Pirelli F1 contract end per Wikipedia (secondary); Ferrari Q3 2026 release; Yahoo Finance, 7 Dec 2026", 14)
    items = [("Dec 2026", "Board approves opening agreement talks; no bid authorised"),
             ("Before talks", "Read Pirelli filings: share count, net debt, EBITDA, lock-up, pre-emption"),
             ("2027 season", "Negotiate the agreement in the tender window"),
             ("After 2027", "F1 deal ends; test gates 1 to 3 only if a bid is still live")]
    if not K.library(sl, "timeline_roadmap", items, box=(0.4, 1.45, 8.4, 4.5)):
        K.chevrons(sl, 0.4, 1.6, 8.4, items)
    K.bullets(sl, 9.1, 1.45, 3.8, 4.5, [
        "Motion: approve agreement talks",
        "Default: walk away from control, keep the agreement",
        "Anchors: %.1f%% margin, EUR %dm cash, $%.2f quote" % (F['m_new'], F['nic'], F['pir'])], size=14, head="Resolution")
    K.sowhat(sl, "Decision: approve agreement talks now; any bid returns to the board only with all gates passed.")

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()
for f in [slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07,
          slide_08, slide_09, slide_10, slide_11, slide_12, slide_13, slide_14]:
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])