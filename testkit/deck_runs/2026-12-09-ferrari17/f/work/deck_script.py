import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

F = dict(px=410.25, sh=177278893, fx=1.1750, debt=2884, undrawn=550, buy=3500, tranche=250,
         flt=54, flt_prev=48, pp=6.26, pl=5.55, ph=6.98, rl=314.63, rh=436.54,
         hv=79, hv_q1=82, camfin=26.2, camfin_max=29.9, exor=21.33, exor_v=32.32,
         trust=10.67, trust_v=16.17, tar_rate=15, us_rev=28, us_ship=25, y10=5.00, bill=4.25,
         beta=0.82, capc=199, capp=130, models=6)
F['mcap'] = F['px'] * F['sh'] / 1e9
F['buy_usd'] = F['buy'] * F['fx'] / 1000
F['buy_pct'] = F['buy_usd'] / F['mcap'] * 100
F['lines_usd'] = F['undrawn'] * F['fx']
F['flt_m'] = F['debt'] * F['flt'] / 100
F['fix_m'] = F['debt'] - F['flt_m']
F['bp100'] = F['flt_m'] * 0.01
F['pos'] = (F['pp'] - F['pl']) / (F['ph'] - F['pl']) * 100
F['be'] = (F['ph'] / F['pp'] - 1) * 100
F['rpos'] = (F['px'] - F['rl']) / (F['rh'] - F['rl']) * 100
F['out'] = 100 - F['hv']
F['out_q1'] = 100 - F['hv_q1']
F['sh_hold'] = F['exor'] + F['trust']
F['vote_hold'] = F['exor_v'] + F['trust_v']
F['dil1'] = 1e9 / F['px'] / F['sh'] * 100
T = 15
N, G, A, M = K.NAVY, K.GREY, K.ACC, K.MG
SRC20F = "Ferrari Form 20-F FY2025 (sec.gov, race-20251231)"
CONSENTS = "Sinochem as seller, Camfin/MTP, Rome's golden power review, antitrust"


def S(prs, n, title, src):
    return K.frame(prs, title, "Source: " + src, n, T)


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.35, text, size=12, bold=True, color=G)


def slide_01(prs, F):
    K.cover(prs, "Ferrari and Pirelli: walk away from a full bid and lock in tyre access by contract",
            "Board paper for Ferrari's CEO and board | December 2026",
            sections=["The answer and the three routes", "Why Ferrari's model does not need tyre scale",
                      "Customers, control and consents", "Balance sheet, price and funding",
                      "Risks, gates and next steps"])


def slide_02(prs, F):
    sl = S(prs, 2, "Walk away from a full Pirelli bid: control is not on sale, so a contract buys the tyre advantage without risking the multiple",
           SRC20F + "; Yahoo Finance close 8 Dec 2026; Clifford Chance, Jul 2023; Pirelli 2025 financial statements. Market cap = $%.2f x %s shares" % (F['px'], format(F['sh'], ',')))
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("$%.1fB" % F['mcap'], "Ferrari market cap", "8 Dec 2026 close x shares"),
        ("EUR %s M" % format(F['debt'], ','), "Ferrari debt", "31 Dec 2025, incl. financial services"),
        ("EUR %.1fB" % (F['buy'] / 1000), "Buyback to 2030", "about %.1f%% of market cap" % F['buy_pct']),
        ("%.1f%%" % F['camfin'], "Camfin/MTP stake in Pirelli", "allowed up to %.1f%%" % F['camfin_max'])], h=1.15)
    rows = [["Route", "What Ferrari gets", "Control", "Consent needed", "Verdict"],
            ["A  Supply and development agreement", "Priority and co-development of Ferrari tyres", "Contractual", "Pirelli only", "Pursue now"],
            ["B  Minority stake", "Seat at the table, no control", "None", "Sinochem sells, Camfin agrees, Rome reviews", "Option, not goal"],
            ["C  Full bid", "A tyre maker that also supplies rivals", "Shared with Camfin, bounded by Rome", CONSENTS, "Walk away"]]
    K.table(sl, 0.4, 2.8, 12.5, [2.9, 3.0, 2.1, 3.0, 1.5], rows, rowh=0.7, size=13, hl={1})
    K.sowhat(sl, "So what: the answer does not hinge on price; consent binds first, and no synergy has been evidenced to pay a premium.")


def slide_03(prs, F):
    sl = S(prs, 3, "Ferrari earns on scarcity, not volume, so Pirelli's tyre volume adds little to its model",
           "Ferrari Q3 2026 results release (ferrari.com, 3 Nov 2026); Reuters, 8 Dec 2026; Pirelli research summary (30 Jun 2026) for the segment split")
    sub(sl, 0.4, 1.45, 6.3, "Pirelli revenue by segment, % (FY2025; Q1 2026 net sales)")
    K.chart(sl, 0.4, 1.8, 6.3, 4.1, ["FY2025", "Q1 2026"],
            [("High value segment", [F['hv'], F['hv_q1']]), ("Outside high value", [F['out'], F['out_q1']])],
            colors=[N, A], fmt='0', stacked=True, legend=True)
    K.bullets(sl, 7.0, 1.45, 5.9, 4.5, [
        "Ferrari's growth comes from personalization and richer mix; its Q3 2026 release credits mix and personalizations",
        "Deliveries stay below the cap set to preserve exclusivity, so extra tyre volume cannot extend scarcity",
        "Guidance was raised on revenue, EBITDA, EPS and industrial free cash flow without any tyre input",
        "Pirelli's premium segment is %d%% of revenue; the other %d%% (%d%% in Q1 2026) is volume Ferrari's model never uses" % (F['hv'], F['out'], F['out_q1'])],
        size=14, head="What it means for the case")
    K.sowhat(sl, "So what: the value of Pirelli to Ferrari is access to a product, not growth, so test cheaper routes to access first.")


def slide_04(prs, F):
    sl = S(prs, 4, "What Ferrari needs from Pirelli is performance, design and driving dynamics, which co-development contracts deliver without ownership",
           SRC20F + "; Ferrari Annual Report 2024")
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (str(F['models']), "New models launched in 2025", "incl. 296 Speciale, Amalfi, 849 Testarossa"),
        ("1st", "Full electric Ferrari: the Luce", "joins the Range line-up"),
        ("2", "Luce reveal phases", "Oct 2025 and Feb 2026")], h=1.15)
    rows = [["What the client buys (20-F)", "What a contract can lock in", "What ownership adds"],
            ["High performance", "Joint tyre development per model, priority on prototypes", "Pirelli's volume tyre business"],
            ["Distinctive design", "Ferrari-specific compounds and sizes, exclusive window", "Tyre plants serving other customers"],
            ["Outstanding driving dynamics", "Shared test data for each new model, including the Luce", "Rival and F1 customers' exposure"]]
    K.table(sl, 0.4, 2.8, 12.5, [3.2, 5.3, 4.0], rows, rowh=0.7, size=14, hl={1, 2, 3})
    K.sowhat(sl, "So what: the Luce's tyre needs are a development question, not an ownership one.")


def slide_05(prs, F):
    sl = S(prs, 5, "Owning the supplier to Ferrari's rivals and the whole F1 grid creates a neutrality conflict that must be sized before any equity route",
           SRC20F + " (FIA 2026 cost caps); Ferrari Q3 call (Yahoo Finance, 4 Nov 2026); brief: Pirelli supplies competitors and the F1 grid")
    rows = [["Test", "Full ownership", "Exclusive-window contract"],
            ["F1 neutrality", "High: owner of the grid's tyre supplier", "Medium: rivals may contest priority"],
            ["Rival road-car customers", "High: may dual-source or leave", "Low: Pirelli keeps its customers"],
            ["Rival revenue at risk", "Gate: size from Pirelli's filing", "Not a capital item"],
            ["Capital at stake", "Control premium over trading price", "Development spend"]]
    K.table(sl, 0.4, 1.45, 7.6, [2.3, 2.7, 2.6], rows, rowh=0.8, size=14, hl={1})
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Pirelli supplies Ferrari's competitors and the entire F1 grid",
        "2026 cost cap: about EUR %d M chassis, $%d M power units; a team-owned supplier invites protest" % (F['capc'], F['capp']),
        "Ferrari expects lower F1 costs from second place, so racing is no reason to spend capital"],
        size=13, head="Why it bites")
    K.sowhat(sl, "So what: ownership puts Ferrari in conflict with its own rivals; size rival revenue at risk before any equity route.")


def slide_06(prs, F):
    sl = S(prs, 6, "Buying Sinochem's stake would not buy control: golden power conditions and Camfin's governance role sit above any holding",
           "Clifford Chance, Jul 2023; Pirelli 2025 consolidated financial statements (DPCM of 16 Jun 2023); Pirelli research summary, 30 Jun 2026")
    sub(sl, 0.4, 1.45, 5.0, "Camfin/MTP stake in Pirelli, % of shares")
    K.chart(sl, 0.4, 1.8, 5.0, 4.1, ["Held", "Authorised ceiling"], [("Camfin/MTP", [F['camfin'], F['camfin_max']])],
            colors=[N], fmt='0.0', point_colors=[N, A])
    items = [("Who sets operations", "Camfin/MTP holds %.1f%% with authority to reach %.1f%%, so it runs Pirelli whatever Sinochem holds" % (F['camfin'], F['camfin_max'])),
             ("What Rome decided", "The 16 Jun 2023 decree let Sinochem's CNRC renew its pact with Camfin only with governance prescriptions that keep Pirelli's Italian character"),
             ("What a buyer inherits", "Sinochem's governance influence has fallen; a foreign buyer of its block faces the same limits and a fresh golden power review")]
    y = 1.45
    for i, (h, d) in enumerate(items):
        K.badge(sl, 5.7, y + 0.05, 0.45, str(i + 1))
        K.tb(sl, 6.3, y, 6.6, 1.4, [[(h, True, N)], d], size=14)
        y += 1.5
    K.sowhat(sl, "So what: Ferrari would pay a control price for a position Rome can block or reshape.")


def slide_07(prs, F):
    sl = S(prs, 7, "A full bid needs four consents Ferrari does not hold: Sinochem as seller, Camfin, Rome's golden power review and antitrust",
           "Clifford Chance, Jul 2023; Pirelli 2025 consolidated financial statements; Pirelli research summary, 30 Jun 2026. Antitrust filing is a legal judgment")
    steps = [("Approach", "Sinochem and Camfin"), ("Golden power", "Rome review"),
             ("Antitrust", "Filing and clearance"), ("Offer", "Terms and funding")]
    if K.library(sl, 'process_flow', steps, box=(0.4, 1.45, 12.5, 1.1)) is None:
        K.chevrons(sl, 0.4, 1.45, 12.5, steps)
    rows = [["Consent", "Holder", "Evidence", "In Ferrari's hands"],
            ["Seller", "Sinochem (CNRC)", "Influence reduced by golden power; stake size and terms undisclosed", "No"],
            ["Cooperation", "Camfin and MTP", "Holds %.1f%%, may go to %.1f%%" % (F['camfin'], F['camfin_max']), "No"],
            ["Golden power", "Italian government", "2023 clearance came with prescriptions", "No"],
            ["Antitrust", "Competition authorities", "Filing and clearance needed", "No"]]
    K.table(sl, 0.4, 2.8, 12.5, [1.9, 2.7, 6.3, 1.6], rows, rowh=0.6, size=14)
    K.sowhat(sl, "So what: price is not the binding constraint; consent and timing are, and no date can be promised.")


def slide_08(prs, F):
    sl = S(prs, 8, "Only the supply agreement needs no approval but Pirelli's; every equity route needs Camfin and Rome and keeps rivals as Pirelli customers",
           "Clifford Chance, Jul 2023; Pirelli research summary, 30 Jun 2026; legal analysis of foreign-investment thresholds for a small stake is a gate on slide 13")
    rows = [["Route", "Control", "Consent", "Capital", "Rival and F1 neutrality exposure", "Verdict"],
            ["Do nothing", "None", "None", "None", "Low: no change", "Leaves access to chance"],
            ["Supply and development agreement", "Contractual", "Pirelli", "Development spend", "Medium: exclusivity window", "Pursue"],
            ["Joint venture", "Shared", "Pirelli, Rome", "Venture funding", "Medium: shared tyre line", "Adds structure, no gain"],
            ["Minority stake", "None", "Sinochem, Camfin, Rome", "Stake price", "Medium: owner but not controller", "Option only"],
            ["Full acquisition", "Shared with Camfin", CONSENTS, "Control premium", "High: owns the grid's supplier", "Walk away"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.7, 1.6, 2.8, 1.6, 2.4, 1.4], rows, rowh=0.7, size=12, hl={2})
    K.sowhat(sl, "So what: neutrality risk rises with ownership; only the contract is Ferrari's to sign and carries the lowest exposure.")


def slide_09(prs, F):
    sl = S(prs, 9, "Ferrari's EUR 2,884M of debt, 54% of it floating, and two anchor holders at 48% of votes leave little room for a leveraged purchase",
           SRC20F + ". Floating split applies 54% to total debt (approximation); EUR to USD at 1.1750 (31 Dec 2025)")
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("EUR %s M" % format(F['undrawn'], ','), "Undrawn committed lines", "about $%.0f M at 1.1750" % F['lines_usd']),
        ("%d%%" % F['flt'], "Debt at floating rates", "up from %d%% a year earlier" % F['flt_prev']),
        ("%.1f%%" % F['sh_hold'], "Shares held by Exor and Trust Piero Ferrari", "%.1f%% of votes, 4 Feb 2026" % F['vote_hold']),
        ("EUR %d M" % F['tranche'], "First buyback tranche, up to", "5 Jan to 15 May 2026")], h=1.15)
    sub(sl, 0.4, 2.7, 5.6, "Debt by rate type, EUR M, 31 Dec 2025")
    K.chart(sl, 0.4, 3.05, 5.6, 2.9, ["Debt"], [("Floating (54%)", [round(F['flt_m'])]), ("Fixed", [round(F['fix_m'])])],
            colors=[A, M], fmt='#,##0', stacked=True, horizontal=True, legend=True)
    K.bullets(sl, 6.3, 2.7, 6.6, 3.3, [
        "A 1-point rise in rates adds about EUR %.0f M a year on the floating part" % F['bp100'],
        "Undrawn lines of EUR %d M are a liquidity backstop, not acquisition funding" % F['undrawn'],
        "Exor and Piero Ferrari have a shareholder agreement, so a share issue needs their support"],
        size=14, head="Why it matters")
    K.sowhat(sl, "So what: debt adds rate risk on a floating book, and stock needs the anchor holders' consent.")


def slide_10(prs, F):
    sl = S(prs, 10, "Any premium above %.1f%% pays more than Pirelli's 52-week high, so the walk-away is standalone value with no synergy credit" % F['be'],
           "Yahoo Finance closes: Ferrari 8 Dec 2026, Pirelli 7 Dec 2026 (PIRC.MI, in dollars as published; no conversion made). Offer = close x (1 + premium); break-even = %.2f / %.2f - 1" % (F['ph'], F['pp']))
    rows = [["Market reference", "Close", "52-week low", "52-week high", "Position in range"],
            ["Ferrari (8 Dec 2026)", "$%.2f" % F['px'], "$%.2f" % F['rl'], "$%.2f" % F['rh'], "%.0f%%" % F['rpos']],
            ["Pirelli (7 Dec 2026)", "$%.2f" % F['pp'], "$%.2f" % F['pl'], "$%.2f" % F['ph'], "%.0f%%" % F['pos']]]
    K.table(sl, 0.4, 1.45, 6.6, [2.0, 0.9, 1.2, 1.3, 1.2], rows, rowh=0.55, size=12, hl={2})
    K.bullets(sl, 0.4, 3.3, 6.6, 2.7, [
        "Walk-away per share = standalone equity value per share plus a stated share of evidenced synergies; evidenced synergy is nil, so the cap is standalone value",
        "Standalone value: price x diluted shares plus net debt gives enterprise value, set against named tyre peers and dated precedents from Pirelli's 2025 statements",
        "The verdict stands at any price, because consents bind first; until the cap is set, bid nothing above $%.2f" % F['ph']],
        size=13, head="Walk-away rule")
    sub(sl, 7.3, 1.45, 5.6, "Offer price per Pirelli share at each premium, $ as published")
    prem = [0, 10, 20, 30]
    vals = [round(F['pp'] * (1 + p / 100), 2) for p in prem]
    K.chart(sl, 7.3, 1.8, 5.6, 4.1, ["Close", "+10%", "+20%", "+30%"], [("Offer", vals)], colors=[N], fmt='0.00',
            point_colors=[M, N, A, A])
    K.sowhat(sl, "So what: a normal control premium lands above the 52-week high, so a bid pays for value the market has never priced.")


def slide_11(prs, F):
    sl = S(prs, 11, "Funding a Pirelli bid forces a choice between diluting holders and paying interest, and either gives up buyback return",
           "Yahoo Finance: RACE close $%.2f (8 Dec 2026), 10-year Treasury %.2f%% (8 Dec 2026); %s. Ticket sizes are illustrative, not a Pirelli price. EUR 3.5B x 1.1750 = $%.2fB" % (F['px'], F['y10'], SRC20F, F['buy_usd']))
    tk = [1, 2, 5]
    shs = [t * 1e9 / F['px'] / 1e6 for t in tk]
    dil = [s * 1e6 / F['sh'] * 100 for s in shs]
    sub(sl, 0.4, 1.45, 5.4, "Dilution of Ferrari's %.1fM shares, %% by ticket size" % (F['sh'] / 1e6))
    K.chart(sl, 0.4, 1.8, 5.4, 4.1, ["$1B", "$2B", "$5B"], [("Dilution", [round(d, 2) for d in dil])], colors=[N], fmt='0.00',
            point_colors=[M, M, A])
    rows = [["Ticket", "Shares issued", "Interest at 5.00%"]] + [
        ["$%dB" % t, "%.2f M" % s, "$%d M" % (t * 1000 * F['y10'] / 100)] for t, s in zip(tk, shs)]
    K.table(sl, 6.1, 1.45, 6.8, [1.8, 2.5, 2.5], rows, rowh=0.5, size=14)
    K.bullets(sl, 6.1, 3.65, 6.8, 2.4, [
        "The buyback is about $%.1fB, %.1f%% of market cap; each dollar sent to Pirelli is a dollar not retired" % (F['buy_usd'], F['buy_pct']),
        "Interest uses the 10-year yield only, before credit spread and tax shield",
        "EPS effect = Pirelli net income less financing cost less buyback forgone"],
        size=14, head="Reading the cost")
    K.sowhat(sl, "So what: either route gives up the return the buyback already targets; no ticket size is justified yet.")


def slide_12(prs, F):
    sl = S(prs, 12, "A %d%% US tariff on %d%% of revenue and a weaker dollar already thin the headroom for an expensive deal" % (F['tar_rate'], F['us_rev']),
           SRC20F + ". High = can stop or reverse the deal; Medium = reduces headroom or returns")
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("%d%%" % F['tar_rate'], "US tariff on EU cars", "from 1 Aug 2025; was 27.5%"),
        ("%d%%" % F['us_rev'], "US share of car and parts revenue", "2025; %d%% of shipments" % F['us_ship']),
        ("1.1750", "USD per EUR", "31 Dec 2025, USD weaker")], h=1.15)
    rows = [["Rank", "Risk", "Rating", "Evidence", "Mitigation"],
            ["1", "Golden power or Camfin blocks the bid", "High", "2023 prescriptions; Camfin sets operations", "Contract route needs no bid"],
            ["2", "Rivals dual-source or F1 questions neutrality", "High", "Pirelli supplies rivals and the grid", "Size rival revenue first"],
            ["3", "Funding competes with the buyback", "Medium", "EUR 3.5B ceiling; %d%% floating debt" % F['flt'], "No bid funded by debt or stock"],
            ["4", "Tariff and weak dollar cut headroom", "Medium", "%d%% tariff on %d%% of revenue" % (F['tar_rate'], F['us_rev']), "Keep cash for returns"]]
    K.table(sl, 0.4, 2.75, 12.5, [0.8, 3.6, 1.1, 3.8, 3.2], rows, rowh=0.62, size=14, hl={1, 2})
    K.sowhat(sl, "So what: the two High risks sit outside Ferrari's control; only the contract route avoids both.")


def slide_13(prs, F):
    sl = S(prs, 13, "A minority stake is worth revisiting only if three gates pass, each with a named owner and a test point",
           SRC20F + "; Clifford Chance, Jul 2023; Pirelli 2025 consolidated financial statements. Owners are roles; test points are sequence triggers")
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("%.1f%%" % F['be'], "Premium that reaches Pirelli's 52-week high", "7 Dec 2026 close"),
        ("EUR %.1fB" % (F['buy'] / 1000), "Buyback to 2030 stays in place", "no bid funded from it"),
        ("%.1f%%" % F['camfin'], "Camfin/MTP stake", "consent needed for any equity route")], h=1.15)
    rows = [["Gate", "Threshold", "Today", "Owner", "Test by"],
            ["Synergy above premium", "Evidenced synergy exceeds premium paid", "Evidenced: nil", "CFO", "Before any approach"],
            ["Rival revenue at risk sized", "Share of Pirelli revenue from rivals, from filings", "Unsized", "CFO", "Before term sheet"],
            ["Sinochem sells, Camfin agrees", "Both consents in writing; Rome filing route cleared", "Neither given", "CEO", "Before any offer"]]
    K.table(sl, 0.4, 2.8, 12.5, [2.9, 4.2, 1.7, 1.2, 2.5], rows, rowh=0.62, size=13)
    K.sowhat(sl, "So what: if any gate fails, the default is the contract alone and the buyback continues.")


def slide_14(prs, F):
    sl = S(prs, 14, "Four dated-by-trigger steps open the contract route now and keep the equity option behind the gates",
           "Gates from slide 13; buyback per " + SRC20F + ". Owners are roles; triggers are sequence points, not calendar dates")
    steps = [("1 Approve", "Board mandate for talks"), ("2 Open talks", "Supply and development terms"),
             ("3 Size", "Rival revenue and standalone value"), ("4 Review", "Minority stake gates")]
    if K.library(sl, 'timeline_roadmap', steps, box=(0.4, 1.45, 12.5, 1.7)) is None:
        K.chevrons(sl, 0.4, 1.45, 12.5, steps)
    rows = [["Action", "Owner", "Trigger"],
            ["Open talks on an exclusive-window supply and development agreement", "CEO", "On board approval"],
            ["Size rival-customer revenue from Pirelli's 2025 filing", "CFO", "Before any term sheet"],
            ["Derive standalone value and the walk-away cap", "CFO", "Before any approach to Camfin"],
            ["Review the minority stake against the three gates", "CEO and board", "After gates are reported"]]
    K.table(sl, 0.4, 3.4, 12.5, [7.2, 2.2, 3.1], rows, rowh=0.5, size=14)
    K.sowhat(sl, "So what: the board's decision today is step 1; everything after it is a gate, not a commitment.")


def slide_15(prs, F):
    sl = S(prs, 15, "What this means: sign the contract route, keep the equity routes behind gates and keep returning cash",
           SRC20F + "; Clifford Chance, Jul 2023; Yahoo Finance closes Dec 2026")
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("4", "Consents for a full bid", "seller, Camfin, Rome, antitrust"),
        ("%.1f%%" % F['be'], "Premium to Pirelli's 52-week high", "a bid prices above the range"),
        ("%.1f%%" % F['dil1'], "Dilution per $1B of stock", "%.2fM new Ferrari shares" % (1e9 / F['px'] / 1e6)),
        ("EUR %.1fB" % (F['buy'] / 1000), "Buyback to 2030", "stays the first use of cash")], h=1.3)
    K.bullets(sl, 0.4, 3.0, 12.5, 2.9, [
        "Pirelli's standalone value, premium and walk-away cap come from its filed net debt, EBITDA and share count (slide 10)",
        "Debt prices off a %.2f%% ten-year yield on a %d%% floating book; stock dilutes holders (slide 11)" % (F['y10'], F['flt']),
        "A %d%% US tariff on %d%% of revenue and a weaker dollar thin the headroom (slide 12)" % (F['tar_rate'], F['us_rev']),
        "Ownership beats a contract only if filings show rival revenue small enough to carve out and synergy above the premium"],
        size=14, head="Why the answer holds")
    K.sowhat(sl, "So what: approve talks on the contract today; default to it and the buyback if any gate fails.")


prs = K.new_prs()
for fn in [slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07, slide_08,
           slide_09, slide_10, slide_11, slide_12, slide_13, slide_14, slide_15]:
    fn(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])