import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- one dict of figures, all from the facts ----
F = dict(
    cell_cn=86, lfp=99, li=60, ni=69, co=75, cat_an=75, graphite_cn=67,
    cap=4.8, out=2.2,
    catl_gwh=464.7, catl_sh=39.2, byd_gwh=194.8, byd_sh=16.4, lges_gwh=108.8, lges_sh=9.2,
    lges_prev=10.9, lges_g=11.3, mkt_g=31.7, mkt=1187, duo_sh=55.6, catl_g=35.7, byd_g=27.7,
    gr_lo=35, gr_hi=40, lico_cov=65, cagr=20, delay="2-3",
    c20=100, c70=140, li_sh20=13, li_sh70=35, cath_lo=50, cath_hi=60, raw_cath=90,
    li_nov=9400, li_jan=14500, li_fix=14000, li_fix_drop=66,
    st_now=52, st_h1=8.3, st_h2=14, st_27=26, st_28=14, st_plan=54,
    cred=7500, cred_n=100000, cred_sv=700, roll=2027,
)
F['util'] = round(F['out'] / F['cap'] * 100)
F['others_sh'] = round(100 - F['catl_sh'] - F['byd_sh'] - F['lges_sh'], 1)
F['slack'] = round(F['cap'] / F['out'], 1)
assert abs(F['st_h2'] + F['st_27'] + F['st_28'] - F['st_plan']) < 0.01
assert abs(F['catl_gwh'] + F['byd_gwh'] - 659.5) < 0.01
TOTAL = 9
NOTE86 = "Cell share: 86% is 2025 production location (Benchmark); the older 78% is cell supply (Columbia CGEP, 2023)."


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=12, color=K.GREY)


def note(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.5, text, size=10, color=K.GREY)


def slide_01(prs, F):
    K.cover(prs,
            "EV battery supply chain: China holds %d%% of cells, but graphite, LFP cathode and 2027 US rules are the tight links" % F['cell_cn'],
            "Board briefing, December 2026",
            sections=["Answer and summary", "Where China controls the chain", "Cell makers and spare capacity",
                      "Minerals, cost and 2027 US rules", "Storage demand and next steps"])


def slide_02(prs, F):
    sl = K.frame(prs, "Cells are not the scarce link: confirm FEOC exposure, then secure graphite, LFP cathode and lithium before 2027",
                 "Source: Benchmark Mineral Intelligence, 18 Feb 2026; IEA Global Critical Minerals Outlook 2025; Columbia CGEP 2023; US Treasury final FEOC rules; EIA 2026. Cell utilisation = 2.2 / 4.8 TWh", 2, TOTAL)
    rows = [["Argument", "Proof", "So what"],
            ["1 The whole chain is exposed", "About %d%% of lithium, %d%% of cells, about %d%% of LFP cathode" % (F['li'], F['cell_cn'], F['lfp']), "Map sourcing to mineral level"],
            ["2 Few non-Chinese cell options", "CATL and BYD hold %.1f%%; LGES fell to %.1f%%" % (F['duo_sh'], F['lges_sh']), "Test them on viability, compliance"],
            ["3 Cells slack, minerals tight", "Cells run at %d%% of capacity; graphite cover %d-%d%%" % (F['util'], F['gr_lo'], F['gr_hi']), "Hedge upstream, price cells on utilisation"],
            ["4 Cost and compliance differ", "Lithium at $70,000/t lifted a cell to about $%d/kWh; FEOC rules gate credits from %d" % (F['c70'], F['roll']), "Index-link lithium; size FEOC first"],
            ["5 Storage will not rescue cells", "Planned US additions %d GW in %d, %d GW in 2028" % (F['st_27'], F['roll'], F['st_28']), "Model storage from the pipeline"]]
    K.table(sl, 0.4, 1.45, 12.5, [3.4, 5.6, 3.5], rows, rowh=0.72, size=14)
    K.sowhat(sl, "So what: confirm our FEOC exposure first, then move sourcing and hedging upstream before the %d transition ends." % F['roll'])


def slide_03(prs, F):
    sl = K.frame(prs, "China's grip runs the whole chain, not just cells: about %d%% of lithium, %d%% of cells, about %d%% of LFP cathode" % (F['li'], F['cell_cn'], F['lfp']),
                 "Source: Columbia CGEP, Battery value chain commentary, 2023; Benchmark Mineral Intelligence, 18 Feb 2026; IEA Global Critical Minerals Outlook 2025; USGS Professional Paper 1802-J", 3, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "China share of world supply, %; basis differs by bar")
    cats = ["Lithium", "Nickel", "Cobalt", "Nat. graphite", "Cathode, anode", "Cells (2025)", "LFP cathode"]
    vals = [F['li'], F['ni'], F['co'], F['graphite_cn'], F['cat_an'], F['cell_cn'], F['lfp']]
    K.chart(sl, 0.4, 1.75, 7.4, 3.75, cats, [("China share", vals)], colors=[K.NAVY], fmt='0',
            point_colors=[K.NAVY] * 6 + [K.ACC], legend=False)
    note(sl, 0.4, 5.52, 7.4, "Mining for lithium, nickel, cobalt; 'over 75%' plotted at 75; LFP cathode is a sub-segment of cathode. " + NOTE86)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "Cathode and anode feed every cell, so moving cells alone leaves the dependency upstream",
        "It persists: by 2035 China supplies over 60% of refined lithium and cobalt and about 80% of graphite and rare earths (IEA)",
        "As dominant graphite exporter China can set world prices (USGS)",
        "LFP is the starkest case: about %d%% of its cathode is Chinese" % F['lfp']], size=14, head="What it means")
    K.sowhat(sl, "So what: the exposure is the whole chain, so map tier-2 and tier-3 sourcing to mineral level.")


def slide_04(prs, F):
    sl = K.frame(prs, "CATL and BYD hold %.1f%% of EV cell installations; LGES, the only non-Chinese top-five maker, grew %.1f%% yet slipped to %.1f%%" % (F['duo_sh'], F['lges_g'], F['lges_sh']),
                 "Source: SNE Research via CnEVPost, 4 Feb 2026; Benchmark Mineral Intelligence, 18 Feb 2026; Columbia CGEP 2023. Others = 100 less the three named", 4, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "Share of 2025 EV battery installations (%s GWh), %%" % format(F['mkt'], ','))
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["CATL", "BYD", "LGES", "All others"],
            [("Share", [F['catl_sh'], F['byd_sh'], F['lges_sh'], F['others_sh']])], colors=[K.NAVY], fmt='0.0',
            point_colors=[K.NAVY, K.NAVY, K.ACC, K.MG], legend=False)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "CATL installed %.1f GWh (+%.1f%%) and BYD %.1f GWh (+%.1f%%): a duopoly that keeps growing" % (F['catl_gwh'], F['catl_g'], F['byd_gwh'], F['byd_g']),
        "LGES grew %.1f%% but the market grew %.1f%%, so its share fell from %.1f%% to %.1f%%" % (F['lges_g'], F['mkt_g'], F['lges_prev'], F['lges_sh']),
        "A non-Chinese cell source is a counterparty-viability and compliance question, not a shortage question",
        "Demand is set to grow %d%% a year for a decade, so the Chinese lead compounds" % F['cagr']], size=14, head="What it means")
    K.sowhat(sl, "So what: test any non-Chinese cell source for viability and compliance only; supply is not the issue.")


def slide_05(prs, F):
    sl = K.frame(prs, "Where cells are slack, minerals are not: 2035 supply outside China covers only %d-%d%% of graphite and rare-earth demand" % (F['gr_lo'], F['gr_hi']),
                 "Source: IEA Global Critical Minerals Outlook 2025 (N-1 supply cover, 2035); Benchmark Mineral Intelligence, 18 Feb 2026; Columbia CGEP 2023", 5, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "Remaining N-1 supply, % of N-1 demand, 2035, IEA low and high end")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["Graphite, rare earths", "Lithium", "Cobalt"],
            [("Low end", [F['gr_lo'], F['lico_cov'], F['lico_cov']]), ("High end", [F['gr_hi'], F['lico_cov'], F['lico_cov']])],
            colors=[K.ACC, K.NAVY], fmt='0', legend=True)
    K.kpi_cards(sl, 8.0, 1.4, 4.9, [("%.1f TWh" % F['cap'], "cell capacity", "2025"), ("%.1f TWh" % F['out'], "cell output", "2025")], h=1.15)
    K.bullets(sl, 8.0, 2.75, 4.9, 3.25, [
        "Capacity is %.1fx output even with %d%% a year demand growth: buyers hold leverage on cells" % (F['slack'], F['cagr']),
        "Nickel and cobalt gaps close only if projects land on schedule; new lithium projects slip %s years" % F['delay'],
        "Counter: slack cells and cheap lithium make diversifying look costly. The slack is in Chinese cells, not graphite or rare earths"], size=14)
    K.sowhat(sl, "So what: negotiate cell prices on utilisation; put sourcing and hedging effort into graphite, LFP cathode and lithium.")


def slide_06(prs, F):
    sl = K.frame(prs, "Lithium price alone moves an LFP cell by about 40%%: $%d/kWh at $20,000/t, $%d/kWh at 2022's $70,000/t" % (F['c20'], F['c70']),
                 "Source: Columbia CGEP, Battery value chain commentary, 2023 (figures as stated); USGS Mineral Commodity Summaries 2025, lithium; PNNL ESGC cost report, Dec 2020", 6, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "LFP cell cost, $/kWh, approximate, at two lithium carbonate prices")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2,
            ["$20,000/t: lithium about %d%%" % F['li_sh20'], "$70,000/t (2022): lithium about %d%%" % F['li_sh70']],
            [("Cell cost", [F['c20'], F['c70']])], colors=[K.NAVY], fmt='0', point_colors=[K.NAVY, K.ACC], legend=False)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "Lithium reaches the cell through the cathode: %d-%d%% of cell cost, of which about %d%% is raw materials" % (F['cath_lo'], F['cath_hi'], F['raw_cath']),
        "Carbonate fell from about $%s/t in January to $%s/t in November; the 2024 fixed-contract average was $%s/t, down %d%%" % (format(F['li_jan'], ','), format(F['li_nov'], ','), format(F['li_fix'], ','), F['li_fix_drop']),
        "LFP cells use cheaper raw materials but more passive parts per Wh (PNNL)",
        "Price and policy shocks are sized as separate scenarios, not as one combined case"], size=14, head="What it means")
    K.sowhat(sl, "So what: budget on a lithium range with index-linked contracts; the 2022 case is the stress test.")


def slide_07(prs, F):
    sl = K.frame(prs, "FEOC rules gate US credits of up to $%s per vehicle, and the 50%% roll-up transition ends in %d" % (format(F['cred'], ','), F['roll']),
                 "Source: US Treasury, final rules on clean vehicle credits (press release jy2323); Legal 500, Prohibited Foreign Entity rules and battery storage, 17 Jul 2026", 7, TOTAL)
    K.kpi_cards(sl, 0.4, 1.4, 12.5, [
        ("$%s" % format(F['cred'], ','), "maximum credit per vehicle", "transferable at sale"),
        ("%s+" % format(F['cred_n'], ','), "credits transferred", "at point of sale"),
        ("$%dM+" % F['cred_sv'], "upfront savings", "to consumers"),
        ("%d" % F['roll'], "roll-up transition ends", "50% rule")], h=1.15)
    rows = [["Rule element", "What it says", "Test for us"],
            ["FEOC (foreign entity of concern)", "Credit eligibility is restricted by ties to certain foreign entities, mainly China", "Which suppliers have such ties?"],
            ["Mineral accounting", "Allocation-based accounting for critical minerals in a cell is permanent", "Can suppliers report by allocation?"],
            ["Credit tiers", "Tiers depend on battery-component and critical-minerals percentages", "Where do our packs sit on each tier?"],
            ["2027 transition end", "The 50% roll-up transition rule stops after 2027", "Revenue linked to credits after 2027"]]
    K.table(sl, 0.4, 2.7, 12.5, [3.2, 5.6, 3.7], rows, rowh=0.6, size=14)
    K.sowhat(sl, "So what: the CFO measures the share of credit-linked revenue that rests on Chinese-sourced components; our exposure is not yet sized.")


def slide_08(prs, F):
    sl = K.frame(prs, "US storage will not absorb surplus cells for long: planned additions fall from %d GW in 2027 to %d GW in 2028" % (F['st_27'], F['st_28']),
                 "Source: EIA Today in Energy, 'Battery storage capacity averaged 70% growth', 2026. Planned total 14 + 26 + 14 = 54 GW", 8, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "US utility-scale battery additions, GW (H1 2026 actual; then plans)")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["H1 2026", "H2 2026", "2027", "2028"],
            [("GW added", [F['st_h1'], F['st_h2'], F['st_27'], F['st_28']])], colors=[K.NAVY], fmt='0.0',
            point_colors=[K.NAVY, K.MG, K.ACC, K.MG], legend=False)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "Storage grew 70%% a year on average to nearly %d GW" % F['st_now'],
        "Plans total %d GW over about 2.5 years, then step down in 2028" % F['st_plan'],
        "History flatters: demand from storage peaks in the same year the FEOC transition ends",
        "No storage-led rescue of cell utilisation should be assumed without company data"], size=14, head="What it means")
    K.sowhat(sl, "So what: model storage demand from the operator pipeline, not from past growth.")


def slide_09(prs, F):
    sl = K.frame(prs, "Confirm FEOC exposure first, then move sourcing and hedging upstream before the %d transition ends" % F['roll'],
                 "Source: pages 3 to 8 of this deck. Owners are proposed roles; dates are to be set by the board at its next meeting", 9, TOTAL)
    rows = [["Action", "Owner (proposed)", "Trigger or date", "Changes if"],
            ["1 Confirm FEOC exposure and credit-linked revenue", "CFO", "First; before the %d transition end" % F['roll'], "Exposure is small: shrink step 3"],
            ["2 Scenario-test credit revenue at %d" % F['roll'], "CFO", "After step 1", "Suppliers meet mineral rules"],
            ["3 Map tier-2 sourcing; hedge graphite, LFP cathode, lithium", "Head of procurement", "Before %d; date to be set" % F['roll'], "Projects land on schedule"],
            ["4 Index-link lithium contracts on a range", "Head of procurement", "Next contract renewal", "Carbonate stays near $%s/t" % format(F['li_nov'], ',')],
            ["5 Price cells on utilisation (%d%% used)" % F['util'], "Head of procurement", "Next cell negotiation", "Spare capacity closes"]]
    K.table(sl, 0.4, 1.45, 12.5, [4.6, 2.3, 2.9, 2.7], rows, rowh=0.72, size=14, hl={1})
    K.sowhat(sl, "So what: default if exposure is not confirmed in time is to treat credit-linked revenue as at risk after %d." % F['roll'])


slides = (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07, slide_08, slide_09)
prs = K.new_prs()
for fn in slides:
    fn(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])