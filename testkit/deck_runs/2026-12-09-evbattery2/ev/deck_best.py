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
F['util'] = round(F['out'] / F['cap'] * 100)                       # 2.2 / 4.8
F['others_sh'] = round(100 - F['catl_sh'] - F['byd_sh'] - F['lges_sh'], 1)
assert abs(F['st_h2'] + F['st_27'] + F['st_28'] - F['st_plan']) < 0.01
assert abs(F['catl_gwh'] + F['byd_gwh'] - 659.5) < 0.01
TOTAL = 7
NOTE86 = "Cell share basis: 86% is 2025 production location (Benchmark); the older 78% is cell supply (Columbia CGEP, 2023)."


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=12, color=K.GREY)


def note(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=10, color=K.GREY)


def slide_01(prs, F):
    K.cover(prs,
            "EV battery supply chain: China holds %d%% of cells, but graphite, LFP cathode and 2027 US rules are the tight links" % F['cell_cn'],
            "Board briefing on where the chain is concentrated and what to do about it, December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, "China holds %d%% of cells, yet cells are slack while graphite, LFP cathode, lithium and 2027 US rules are tight" % F['cell_cn'],
                 "Source: Benchmark Mineral Intelligence, 18 Feb 2026; IEA Global Critical Minerals Outlook 2025; Columbia CGEP 2023; US Treasury final FEOC rules; EIA. Utilisation = 2.2 / 4.8 TWh", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.4, 12.5, [
        ("%d%%" % F['cell_cn'], "China share of 2025 cell production", "the visible concentration"),
        ("%d%%" % F['util'], "cell capacity used", "%.1f of %.1f TWh in 2025" % (F['out'], F['cap'])),
        ("%d-%d%%" % (F['gr_lo'], F['gr_hi']), "2035 graphite, rare-earth cover", "N-1 supply outside China"),
        ("%d" % F['roll'], "50%% roll-up rule ends", "storage adds peak at %d GW" % F['st_27'])], h=1.15)
    rows = [["Finding", "Evidence", "What we do"],
            ["1 Exposure is the whole chain", "About %d%% of lithium mining, %d%% of cells, about %d%% of LFP cathode" % (F['li'], F['cell_cn'], F['lfp']), "Map tier-2 and tier-3 sourcing to mineral level"],
            ["2 Few non-Chinese cell options", "CATL and BYD hold %.1f%% of installations; LGES fell to %.1f%%" % (F['duo_sh'], F['lges_sh']), "Test them on viability and compliance"],
            ["3 Cells slack, minerals tight", "Capacity is %.1fx output; graphite cover is %d-%d%%" % (F['cap'] / F['out'], F['gr_lo'], F['gr_hi']), "Hedge graphite, LFP cathode, lithium"],
            ["4 Cost and compliance differ", "Lithium at $70,000/t lifted cell cost from ~$100 to ~$140/kWh; FEOC gates credits", "Size each; confirm FEOC exposure first"]]
    K.table(sl, 0.4, 2.8, 12.5, [3.2, 5.6, 3.7], rows, rowh=0.58, size=14)
    K.sowhat(sl, "So what: confirm our FEOC exposure first, then diversify upstream before the 2027 transition ends.")


def slide_03(prs, F):
    sl = K.frame(prs, "China's share of world supply climbs from about %d%% in lithium to %d%% in cells and about %d%% in LFP cathode" % (F['li'], F['cell_cn'], F['lfp']),
                 "Source: Columbia CGEP, Battery value chain commentary, 2023; Benchmark Mineral Intelligence, 18 Feb 2026; IEA Global Critical Minerals Outlook 2025; USGS Professional Paper 1802-J", 3, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "China share of world supply by stage, %; bases differ by stage (mining, supply, production location)")
    cats = ["Lithium", "Nickel", "Cobalt", "Cathode, anode", "Cells (2025)", "LFP cathode"]
    vals = [F['li'], F['ni'], F['co'], F['cat_an'], F['cell_cn'], F['lfp']]
    K.chart(sl, 0.4, 1.75, 7.4, 3.9, cats, [("China share", vals)], colors=[K.NAVY], fmt='0',
            point_colors=[K.NAVY] * 5 + [K.ACC], legend=False)
    note(sl, 0.4, 5.68, 7.4, "Lithium about 60%; cathode and anode 'over 75%' plotted at 75. No sourced pack-assembly share exists. " + NOTE86)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "Cathode and anode, over %d%% Chinese, feed every cell, so moving cells alone leaves the dependency upstream" % F['cat_an'],
        "It persists: by 2035 China supplies over 60%% of refined lithium and cobalt and about 80%% of graphite and rare earths (IEA)",
        "China makes about %d%% of natural graphite and, as dominant exporter, can set world prices (USGS)" % F['graphite_cn'],
        "Pack assembly is unmeasured: the facts give no sourced share"], size=14, head="What it means")
    K.sowhat(sl, "So what: the exposure is the whole chain, not one stage. Map sourcing to mineral level.")


def slide_04(prs, F):
    sl = K.frame(prs, "CATL and BYD hold %.1f%% of EV cell installations; LGES, the only non-Chinese top-five maker, grew %.1f%% yet slipped to %.1f%%" % (F['duo_sh'], F['lges_g'], F['lges_sh']),
                 "Source: SNE Research via CnEVPost, 'Global EV battery market share in 2025', 4 Feb 2026; Benchmark Mineral Intelligence, 18 Feb 2026; Columbia CGEP 2023. Others = 100 less the three named", 4, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "Share of 2025 global EV battery installations (%d GWh), %%" % F['mkt'])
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
                 "Source: IEA Global Critical Minerals Outlook 2025 (N-1 supply cover, 2035); Benchmark Mineral Intelligence, 18 Feb 2026; Columbia CGEP 2023; USGS MCS 2025", 5, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "Remaining N-1 supply as % of N-1 demand, 2035, low and high end of IEA range")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["Graphite and rare earths", "Lithium", "Cobalt"],
            [("Low end", [F['gr_lo'], F['lico_cov'], F['lico_cov']]), ("High end", [F['gr_hi'], F['lico_cov'], F['lico_cov']])],
            colors=[K.ACC, K.NAVY], fmt='0', legend=True)
    K.kpi_cards(sl, 8.0, 1.4, 4.9, [("%.1f TWh" % F['cap'], "cell capacity", "2025"), ("%.1f TWh" % F['out'], "cell output", "2025")], h=1.15)
    K.bullets(sl, 8.0, 2.75, 4.9, 3.25, [
        "Capacity is %.1fx output even with %d%% a year demand growth: buyers hold leverage on cells" % (F['cap'] / F['out'], F['cagr']),
        "Nickel and cobalt gaps close only if projects land on schedule; new lithium projects slip %s years" % F['delay'],
        "Counter: slack cells and cheap lithium make diversifying look costly. The slack is in Chinese cells, not graphite or rare earths"], size=14)
    K.sowhat(sl, "So what: negotiate cell prices on utilisation; put sourcing and hedging effort into graphite, LFP cathode and lithium.")


def slide_06(prs, F):
    sl = K.frame(prs, "At $70,000/t lithium in 2022 an LFP cell cost about $%d/kWh, against about $%d/kWh at $20,000/t" % (F['c70'], F['c20']),
                 "Source: Columbia CGEP, Battery value chain commentary, 2023 (figures as stated, not recomputed); USGS Mineral Commodity Summaries 2025, lithium; PNNL ESGC cost report, Dec 2020", 6, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "LFP cell cost, $/kWh, approximate, at two lithium carbonate prices")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2,
            ["$20,000/t: lithium about %d%%" % F['li_sh20'], "$70,000/t (2022): lithium about %d%%" % F['li_sh70']],
            [("Cell cost", [F['c20'], F['c70']])], colors=[K.NAVY], fmt='0', point_colors=[K.NAVY, K.ACC], legend=False)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "Lithium reaches the cell through the cathode: %d-%d%% of cell cost, of which about %d%% is raw materials" % (F['cath_lo'], F['cath_hi'], F['raw_cath']),
        "Carbonate fell from about $%s/t in January to $%s/t in November; the 2024 fixed-contract average was $%s/t, down %d%%" % (format(F['li_jan'], ','), format(F['li_nov'], ','), format(F['li_fix'], ','), F['li_fix_drop']),
        "LFP cathode materials are cheaper but need more passive elements per Wh (PNNL)",
        "Assumption: the facts do not show whether price and policy shocks coincide, so we treat them as independent"], size=14, head="What it means")
    K.sowhat(sl, "So what: budget on a lithium range with index-linked contracts; the 2022 case is the stress test.")


def slide_07(prs, F):
    sl = K.frame(prs, "The 50%% roll-up transition rule ends in %d, the year planned US storage additions peak at %d GW before halving to %d GW" % (F['roll'], F['st_27'], F['st_28']),
                 "Source: US Treasury final FEOC rules press release; EIA Today in Energy, 'Battery storage capacity averaged 70% growth', 2026. Planned total 14 + 26 + 14 = 54 GW", 7, TOTAL)
    sub(sl, 0.4, 1.4, 7.4, "US utility-scale battery storage additions, GW (H1 2026 actual; later periods operator plans)")
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["H1 2026", "H2 2026", "2027", "2028"],
            [("GW added", [F['st_h1'], F['st_h2'], F['st_27'], F['st_28']])], colors=[K.NAVY], fmt='0.0',
            point_colors=[K.NAVY, K.MG, K.ACC, K.MG], legend=False)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.6, [
        "FEOC: final rules make allocation-based mineral accounting permanent; the 50%% roll-up transition ends %d" % F['roll'],
        "Credit tiers depend on battery-component and critical-minerals percentages; up to $%s is transferable at sale (%s+ transferred, $%dM+ upfront)" % (format(F['cred'], ','), format(F['cred_n'], ','), F['cred_sv']),
        "Storage reached nearly %d GW; plans total %d GW over about 2.5 years, then fall in 2028" % (F['st_now'], F['st_plan']),
        "Our FEOC exposure is not in the facts: it is the first gate"], size=14, head="What it means")
    K.sowhat(sl, "So what: confirm FEOC exposure first, scenario-test credit-linked revenue at the 2027 end, and model storage from the pipeline.")


for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    pass

prs = K.new_prs()
for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    fn(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])