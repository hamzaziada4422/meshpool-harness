import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {"china_battery_cell_capacity_share_pct": 85.0, "china_natural_graphite_production_share_pct": 79.0, "china_anode_production_share_pct": 85.0, "china_cathode_production_share_pct": 70.0, "china_processed_minerals_export_share_pct": 58.0, "china_lithium_mining_share_pct": 18.0, "china_raw_mineral_import_share_pct": 46.0, "ev_sales_2026_m": 23.3}

def slide_01(prs, F):
    K.cover(
        prs,
        "EV battery supply chain: China holds about 80% of cell capacity, and export licences now decide who gets materials",
        "Where the chain is concentrated and what leadership should do about licence exposure",
        footer="December 2026",
    )

def _p02_figs(F):
    d = dict(li21=10, li23=F.get('china_lithium_mined', 18), gr_proc=90, cell80=80,
             cell_val=F.get('china_cell_capacity', 85), au21=53, ch21=24, cap25=25)
    d['gap'] = d['gr_proc'] - d['li21']
    return d

def slide_02(prs, F):
    D = _p02_figs(F)
    title = ("China's lead is downstream: %d%% of lithium mining in 2021, but over %d%% of graphite "
             "processing and about %d%% of cell capacity") % (D['li21'], D['gr_proc'], D['cell80'])
    src = ("Source: Wikipedia, Lithium-ion battery (lithium 2021, cell capacity); EIA, China dominates global trade of "
           "battery minerals (2023-24 figures, graphite processing, cell value); years differ, not a time series")
    sl = K.frame(prs, title, src, 2, 7)
    K.tb(sl, 0.4, 1.4, 7.6, 0.3, "China's share by stage of the chain, % (years differ, see labels)", size=14, bold=True)
    cats = ["Lithium mining, 2021", "Lithium mining, 2023", "Cell capacity, undated",
            "Cell capacity by value, 2023", "Graphite processing, undated"]
    vals = [D['li21'], D['li23'], D['cell80'], D['cell_val'], D['gr_proc']]
    pc = [K.MG, K.MG, K.NAVY, K.NAVY, K.ACC]
    K.chart(sl, 0.4, 1.75, 7.6, 4.2, cats, [("China share", vals)], fmt='0', horizontal=True,
            point_colors=pc, legend=False)
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Mining is not China's strength: Australia held %d%% and Chile %d%% of 2021 lithium extraction, China %d%%" % (D['au21'], D['ch21'], D['li21']),
        "By 2023 China mined about %d%%, and Chinese firms control %d%% of mining capacity" % (D['li23'], D['cap25']),
        "The gap between graphite processing and 2021 lithium mining is about %d points (%d minus %d)" % (D['gap'], D['gr_proc'], D['li21']),
        "Cell capacity is about %d%% and nearly %d%% by value in 2023" % (D['cell80'], D['cell_val']),
        "Bars use different years and sources, so they show a pattern, not a measured progression",
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: mine off-take alone does not cut exposure; map dependence at the processing and cell stages.")

def slide_03(prs, F):
    comp = [("Anodes", 85), ("Electrolytes", 82), ("Separators", 74), ("Cathodes", 70)]
    sl = K.frame(prs, "China makes 85% of anodes, 82% of electrolytes, 74% of separators and 70% of cathodes, so a non-Chinese cell plant still depends on it",
                 "Source: U.S. Energy Information Administration, 'China dominates global trade of battery minerals' (2022 component shares; cobalt ownership undated; Argentina lithium triangle via NGA Tearline Project)", 3, 7)
    K.tb(sl, 0.4, 1.4, 7.4, 0.35, [[("China's share of world production of each cell component", True, K.NAVY)]], size=14)
    K.tb(sl, 0.4, 1.75, 7.4, 0.3, "% of world production, 2022", size=12, color=K.GREY)
    K.chart(sl, 0.4, 2.1, 7.4, 3.75, [c[0] for c in comp], [("China share", [c[1] for c in comp])],
            fmt='0"%"', point_colors=[K.ACC, K.NAVY, K.NAVY, K.NAVY], labels=True, legend=False)
    K.bullets(sl, 8.1, 1.4, 4.8, 4.5, [
        "Anode is the deepest dependency at 85%; cathode, the most Chinese-light component, is still 70%",
        "Chinese companies own 80% of cobalt production in Congo-Kinshasa, which hosts over half of global cobalt (EIA, undated)",
        "Chinese investment in Argentine projects gives access to the lithium triangle, which holds 50% of world lithium",
        "Control reaches upstream of the cell plant, so a cell plant built outside China still imports Chinese materials"],
        size=14, head="What the numbers mean")
    K.sowhat(sl, "So what: pair every localised cell plant with a materials plan covering anode, electrolyte, separator and cathode supply.")

def _p04_figs(F):
    g = {}
    g['cap'] = 4.0
    g['cn'] = 80
    g['eu_lo'], g['eu_hi'] = 6, 7
    g['tw'] = g['cap'] * g['cn'] / 100
    g['gap'] = g['cn'] - g['eu_hi']
    g['pack'] = 74
    g['trade'] = 58
    g['lfp'] = 55
    return g

def slide_04(prs, F):
    g = _p04_figs(F)
    title = ("China holds over %d%% of %d TWh nameplate cell capacity, against %d%% to %d%% each for the EU and US"
             % (g['cn'], g['cap'], g['eu_lo'], g['eu_hi']))
    src = ("Source: discoveryalert.com, Record EV Growth Masks a Split Between Lithium and Nickel Demand, 18 Sep 2026; "
           "EIA, China dominates global trade of battery minerals (2023 UN Comtrade data). "
           "Arithmetic: 4 TWh x 80% = 3.2 TWh; 80 - 7 = 73 points")
    sl = K.frame(prs, title, src, 4, 7)

    K.tb(sl, 0.4, 1.4, 7.6, 0.3,
         "Share of global nameplate cell capacity, end-2025, % (China 'more than 80%', EU and US 'between 6% and 7%')",
         size=14, bold=True, color=K.NAVY)
    K.chart(sl, 0.4, 1.75, 7.6, 2.55,
            ["China (over)", "EU (upper end)", "US (upper end)"],
            [("Share of capacity", [g['cn'], g['eu_hi'], g['eu_hi']])],
            horizontal=True, fmt='0"%"', legend=False,
            point_colors=[K.ACC, K.MG, K.MG])

    K.tb(sl, 0.4, 4.4, 7.6, 0.3,
         "Where China sits along the chain, most recent figure given",
         size=14, bold=True, color=K.NAVY)
    K.chevrons(sl, 0.4, 4.75, 7.6, [
        ("Cells", "over 80% of capacity, end-2025"),
        ("Packs and components", "74% of exports, 2023"),
        ("Materials, packs, components", "58% of interregional trade, 2023"),
    ])

    K.bullets(sl, 8.3, 1.4, 4.65, 4.6, [
        "China's cell capacity is about %.1f TWh of %d TWh, a lead of %d+ points over either the EU or the US"
        % (g['tw'], g['cap'], g['gap']),
        "The lead extends past the cell: China ships %d%% of battery pack and component exports (2023), so buying packs does not escape it" % g['pack'],
        "It also carries %d%% of interregional trade in battery materials, packs and components (2023)" % g['trade'],
        "LFP holds above %d%% of the market, and China makes about %d%% of output: we infer the scale sits in LFP" % (g['lfp'], g['cn']),
        "The facts give no build timeline for EU or US capacity; do not assume substitutes within one contract cycle",
    ], size=14, head="What it means for supply")

    K.sowhat(sl, "So what: plan for dependence on Chinese cells over the medium term, not for substitute capacity within one contract cycle.")

def slide_05(prs, F):
    sl = K.frame(prs, "China's November 2025 licensing covers cathode, precursors, graphite anodes and equipment, so a signed off-take no longer secures supply",
                 "Source: discoveryalert.com, Record EV Growth Masks a Split Between Lithium and Nickel Demand, 18 Sep 2026; EIA, China dominates global trade of battery minerals", 5, 7)
    K.tb(sl, 0.4, 1.4, 12.5, 0.35, "Controlled items and what each licence puts at risk, status as reported at 18 Sep 2026", size=14, bold=True)
    rows = [
        ["Controlled item", "Control and date", "Why a contract is not enough", "China's position (year)"],
        ["Cells of 300 Wh/kg or more", "Licence required from 8 Nov 2025", "Highest-energy cells need approval before shipment", "About 80% of cell capacity (F4, undated)"],
        ["High-density cathode and precursors", "Licence required, Nov 2025", "Non-Chinese gigafactories need dual-use licences to secure materials", "70% of cathodes (2022)"],
        ["Graphite anodes", "Licence required, Nov 2025; export curbs since 2023", "Curbs already expected to cut graphite exports in 2024 and 2025", "85% of anodes (2022); 79% of natural graphite (2024)"],
        ["Battery manufacturing equipment", "Licence required, Nov 2025", "A new plant outside China needs licensed tools as well as materials", "Not quantified in the facts"],
        ["Current regime status", "Some measures suspended; revised controls expected through at least Nov 2026", "Renewal, lapse or widening since is unverified at 9 Dec 2026", "Confirm before the board relies on it"],
    ]
    K.table(sl, 0.4, 1.8, 12.5, [2.6, 3.2, 3.9, 2.8], rows, rowh=0.62, size=14, hl={5})
    K.sowhat(sl, "So what: treat contracts as necessary, not sufficient. Add licence monitoring and confirm the current regime first.")

def slide_06(prs, F):
    sales26 = 23.3
    growth = 0.11
    base25 = sales26 / (1 + growth)
    add = sales26 - base25
    gr_cn = F.get('china_graphite', 79)
    sl = K.frame(prs, "EV sales of 23.3 million raise the cost of disruption, and graphite buyers hold little pricing power",
                 "Source: BloombergNEF Electric Vehicle Outlook, 16 Jun 2026; EIA Today in Energy (US battery storage, 2026; China battery minerals trade, citing USGS 2024); WIPO graphite patent landscape; USGS Graphite, 2017. Arithmetic: 23.3 / 1.11 = %.1f million" % base25, 6, 7)
    K.tb(sl, 0.4, 1.4, 12.5, 0.35, "Headline numbers: demand growth and graphite exposure", size=14, bold=True)
    K.kpi_cards(sl, 0.4, 1.8, 12.5, [
        ("%.1f million" % sales26, "Passenger EV sales, 2026", "Up 11%% on about %.0f million in 2025 (BNEF; derived)" % base25),
        ("About 52 GW", "US utility battery storage, mid-2026", "About 70% a year growth over three years (EIA); non-EV demand"),
        ("%d%%" % gr_cn, "China share of natural graphite, 2024", "1.27 million short tons (EIA citing USGS)"),
        ("10-15%", "Share of graphite output used in batteries", "Battery buyers are a minority of demand (WIPO)"),
    ], h=1.4)
    K.tb(sl, 0.4, 3.45, 6.1, 0.35, "Why growth raises the stakes", size=14, bold=True)
    K.bullets(sl, 0.4, 3.85, 6.1, 2.15, [
        "About %.1f million extra EV sales in one year, all needing cells, anodes and cathodes from the same concentrated chain" % add,
        "Grid storage adds a second claimant on the same cells: US capacity is up about 70% a year, so buyers compete for supply",
        "Any licence delay now idles more vehicles than a year ago",
    ], size=14)
    K.tb(sl, 6.8, 3.45, 6.1, 0.35, "Why graphite buyers lack leverage", size=14, bold=True)
    K.bullets(sl, 6.8, 3.85, 6.1, 2.15, [
        "Batteries take only 10-15% of graphite output, so battery buyers do not steer the market (our inference)",
        "China made %d%% of natural graphite in 2024 and has restricted graphite exports since 2023" % gr_cn,
        "A 2017 USGS source says China, as dominant exporter, can set world prices; the source is dated, the pattern is not",
    ], size=14)
    K.sowhat(sl, "So what: growth raises the cost of every disruption, and scale alone will not give buyers leverage over graphite.")

def slide_07(prs, F):
    sl = K.frame(prs, "Manage licence exposure, not only contracts: map component dependence, buffer stock and qualify second sources",
                 "Source: EIA, 'China dominates global trade of battery minerals' (2022-2024 data); discoveryalert.com, 18 Sep 2026; BloombergNEF EV Outlook, 16 Jun 2026", 7, 7)
    cell = 4.0 * 0.80
    base25 = F.get('ev_sales_2026', 23.3) / 1.11
    rows = [
        ["Finding (page)", "Evidence", "Action for leadership", "Trigger to act"],
        ["1. Components (p3)", "China: anodes 85%, electrolytes 82%, separators 74%, cathodes 70% (2022)",
         "Map each cell source back to its component origin", "Any single-country component share above 70%"],
        ["2. Cells (p4)", "China over 80% of 4 TWh, about %.1f TWh; EU and US 6-7% each (end-2025)" % cell,
         "Plan for dependence over the medium term; no substitute capacity within one contract cycle", "Any contract renewal or new plant decision"],
        ["3. Licences (p5)", "Licences since 8 Nov 2025 for cathode, precursors, graphite anodes, equipment",
         "Add licence monitoring, buffer stock and qualified second sources", "Confirm the current regime before the board relies on it"],
        ["4. Demand (p6)", "EV sales %.1f million in 2026, up 11%% from about %.0f million; batteries 10-15%% of graphite" % (F.get('ev_sales_2026', 23.3), base25),
         "Do not expect scale to give leverage over graphite pricing", "Graphite export curbs tighten"],
    ]
    K.table(sl, 0.4, 1.45, 12.5, [2.0, 4.1, 3.9, 2.5], rows, rowh=0.72, size=14, hl={3})
    K.sowhat(sl, "So what: approve a licence-exposure review now; the status of the controls after November 2026 is unverified and must be confirmed first.")

prs = K.new_prs()


def run(fn):
    try:
        fn(prs, F)
    except Exception:
        traceback.print_exc(file=sys.stderr)


run(slide_01)
run(slide_02)
run(slide_03)
run(slide_04)
run(slide_05)
run(slide_06)
run(slide_07)
try:
    print(K.lint(prs))
except Exception:
    pass
prs.save(os.environ['DECK_OUT'])
