import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {"ocean_share_pct": 96.5, "freshwater_share_pct": 2.5, "surface_land_cover_pct": 71.0, "glacier_share_freshwater_pct": 68.7, "groundwater_share_freshwater_pct": 30.1, "surface_freshwater_share_pct": 1.2, "lakes_share_surface_freshwater_pct": 20.9, "rivers_share_surface_freshwater_pct": 0.49, "total_water_volume_km3": 1386.0, "annual_ocean_evaporation_km3": 434000.0, "annual_precipitation_km3": 505000.0, "ocean_evaporation_share_pct": 86.0}

def slide_01(prs, F):
    K.cover(prs,
            "The water cycle: the same water keeps moving, and only a sliver of it is within easy reach",
            "An explainer for a general audience, December 2026")

def _p02_nodes():
    return [
        ("Evaporation", "Sunlight heats oceans, lakes and streams; liquid water becomes vapor"),
        ("Condensation", "Vapor, plus transpiration from plants, cools into clouds"),
        ("Precipitation", "Water returns to Earth as rain or snow"),
        ("Runoff and infiltration", "Water runs off into rivers or soaks into groundwater, then flows back to the sea"),
    ]

def slide_02(prs, F):
    sl = K.frame(prs, "The sun drives a closed loop that moves water rather than using it up, so shortage means wrong place or time",
                 "Source: NASA Science, Climate and Earth's Energy Budget (2009); UCAR Center for Science Education, The Water Cycle; NOAA, The water cycle", 2, 7)
    K.tb(sl, 0.4, 1.4, 7.3, 0.3, "The four main stages of the loop, each feeding the next", size=14, bold=True)
    K.cycle(sl, 0.4, 1.75, 7.3, 4.2, _p02_nodes(), center="Closed loop")
    K.kpi_cards(sl, 8.0, 1.45, 4.9, [("25%", "of incoming solar energy leaves the surface as evaporation", "NASA energy budget")], h=1.15)
    K.bullets(sl, 8.0, 2.9, 4.9, 3.05, [
        "Evaporation from oceans, lakes and streams and transpiration from plants feed condensation; precipitation then enters groundwater or runs off",
        "NOAA's fuller diagram adds sublimation from ice and snow, deposition, plant uptake and groundwater flow, so water has many routes but no exit",
        "Because nothing leaves the loop, a shortage means water is elsewhere or arrives at another time",
    ], size=14, head="What the loop shows")
    K.sowhat(sl, "So what: ask whether water is in the right place at the right time, not whether the planet has enough.")

def slide_03(prs, F):
    # figures: one value each, from the facts (USGS via NOAA / USGS Water Science School)
    ocean, fresh, saline = 96.5, 2.5, 0.9
    ice, gw, surf = 68.7, 30.1, 1.2
    gice, lake, river = 69.0, 20.9, 0.49
    lr_fresh = (lake + river) / 100 * surf        # lakes and rivers, % of freshwater
    riv_fresh = river / 100 * surf               # rivers alone, % of freshwater
    surf_all = surf / 100 * fresh                # surface and other, % of all water

    sl = K.frame(prs, "Of all water, 96.5% is ocean and only 2.5% is fresh, and lakes and rivers hold about 0.3% of that",
                 "Source: USGS Water Science School, 'Where is Earth's Water?' and 'Freshwater (Lakes and Rivers) and the Water Cycle' (2026); NOAA, The water cycle. Derived: (20.9% + 0.49%) x 1.2% = %.2f%%; 0.49%% x 1.2%% = %.3f%%; 1.2%% x 2.5%% = %.2f%%." % (lr_fresh, riv_fresh, surf_all) if False else
                 "Source: USGS Water Science School, 'Where is Earth's Water?' and 'Freshwater (Lakes and Rivers) and the Water Cycle' (2026); NOAA, The water cycle. Derived in code: (20.9% + 0.49%) x 1.2% = {:.2f}%; 0.49% x 1.2% = {:.3f}%; 1.2% x 2.5% = {:.2f}% of all water.".format(lr_fresh, riv_fresh, surf_all),
                 3, 7)
    K.tb(sl, 0.4, 1.45, 7.4, 0.3, "Each layer is a share of the layer above it, % (shares may not sum to 100 because of rounding)", size=14, bold=True, color=K.NAVY)
    rows = [
        ["Layer", "What it splits into", "Share is of"],
        ["1  All water", "Ocean %.1f%%, freshwater %.1f%%, other saline %.1f%%" % (ocean, fresh, saline), "All water"],
        ["2  Freshwater", "Ice %.1f%%, groundwater %.1f%%, surface and other %.1f%%" % (ice, gw, surf), "Freshwater"],
        ["3  Surface and other", "Ground ice %.1f%%, lakes %.1f%%, rivers %.2f%%" % (gice, lake, river), "Surface and other freshwater"],
        ["4  Lakes and rivers", "About 0.3%% of freshwater (%.2f%% derived); rivers alone %.3f%%" % (lr_fresh, riv_fresh), "Freshwater"],
    ]
    K.table(sl, 0.4, 1.85, 7.4, [1.9, 3.7, 1.8], rows, rowh=0.78, size=14, hl={4},
            fmt={(4, 0): dict(fill=K.ACC, bold=True, color=K.WHITE),
                 (4, 1): dict(fill=K.ACC, bold=True, color=K.WHITE),
                 (4, 2): dict(fill=K.ACC, bold=True, color=K.WHITE)})
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Ocean is %.1f%% of all water; freshwater is only %.1f%%." % (ocean, fresh),
        "%.1f%% of freshwater is ice and %.1f%% is groundwater, so only %.1f%% is surface and other water." % (ice, gw, surf),
        "Lakes and rivers come to about 0.3%% of freshwater, and rivers alone to %.3f%%." % riv_fresh,
        "Surface and other freshwater is about %.2f%% of all water." % surf_all,
        "Yet most of the water people use each day comes from these surface sources.",
    ], size=14, head="What the nesting means")
    K.sowhat(sl, "So what: the water people rely on daily is a sliver, so small changes in rivers, lakes or shallow stores matter greatly.")

def slide_04(prs, F):
    sl = K.frame(prs, "Water spends about 9 days in the air but over 3,000 years in the ocean, so slow stores refill slowly",
                 "Source: Hydrol. Earth Syst. Sci. 21, 779 (2017); UCAR Center for Science Education, The Water Cycle; Princeton Univ. Press, s9772 ch. 1 (2012)", 4, 7)
    cats = ["Atmosphere", "Soil water", "Ocean", "Oldest Antarctic ice"]
    # years: 8.9 days; 1-2 months (midpoint 1.5 months = 0.125 yr); 3,000+ yr; 2.7 million yr
    vals = [round(8.9 / 365, 3), round(1.5 / 12, 3), 3000, 2700000]
    K.tb(sl, 0.4, 1.3, 7.4, 0.3, "Typical time a water drop stays in each store, years (log scale in text labels)", size=14, bold=True, color=K.NAVY)
    rows = [["Store", "Typical stay", "Years (approx.)", "Times the atmosphere"],
            ["Atmosphere", "8.9 ± 0.4 days", "0.02", "1x"],
            ["Soil water", "1 to 2 months, varies greatly", "0.1", "about 7x (1.5 months)"],
            ["Ocean", "over 3,000 years", "3,000+", "about 120,000x"],
            ["Oldest Antarctic ice", "2.7 million years", "2,700,000", "about 110 million x"]]
    K.table(sl, 0.4, 1.7, 7.4, [1.9, 2.4, 1.3, 1.8], rows, rowh=0.62, size=14, hl={3},
            fmt={(3, 0): dict(fill=K.ACC, bold=True, color=K.WHITE), (3, 1): dict(fill=K.ACC, bold=True, color=K.WHITE),
                 (3, 2): dict(fill=K.ACC, bold=True, color=K.WHITE), (3, 3): dict(fill=K.ACC, bold=True, color=K.WHITE)},
            align_right_from=2)
    K.tb(sl, 0.4, 4.9, 7.4, 1.0,
         "Footnote: years = days / 365 or months / 12; soil uses the 1.5-month midpoint. Multiples are arithmetic on those years (3,000 / 0.0244 is about 123,000, shown rounded). Lakes, rivers, glaciers and shallow groundwater sit between these extremes with no simple average (Princeton, 2012).",
         size=11, color=K.GREY)
    K.bullets(sl, 8.1, 1.3, 4.8, 4.7, [
        "Air water turns over in 8.9 ± 0.4 days, so rain tracks recent evaporation",
        "Soil water stays one to two months, so a dry spell shows up within weeks",
        "A drop may spend over 3,000 years in the ocean, so large stores change very slowly",
        "The oldest Antarctic ice has sat there 2.7 million years: once melted, it does not return on human timescales",
        "Rivers, lakes, glaciers and shallow groundwater fall in between, with no simple average"],
        size=14, head="What the numbers mean")
    K.sowhat(sl, "So what: rain can recover after a drought, but drawn-down aquifers and shrinking ice cannot, so protect slow stores first.")

def slide_05(prs, F):
    ocean_pct = F.get('ocean_precip_share', 86)
    evap = F.get('ocean_evaporation', 434000)
    p_ocean, p_land = 403500, 116500
    run_off, land_evap = 45900, 70600
    tot = p_ocean + p_land
    land_share = round(100 * p_land / tot, 1)
    ocean_share = round(100 - land_share, 1)
    area_ocean = 71
    area_land = 100 - area_ocean
    fmt = lambda v: f"{v:,.0f}"
    sl = K.frame(prs, "The ocean supplies 86% of evaporation and gets most of its rain back, so land depends on a thin share",
                 "Source: NASA, satellite water-movement estimates (8 Jul 2015); UCAR Center for Science Education, The Water Cycle; NOAA JetStream (20 Mar 2025); biologyinsights.com (5 Jan 2026) for the 22-23% land share. Land share derived: 116,500 / (403,500 + 116,500)", 5, 7)
    K.tb(sl, 0.4, 1.45, 6.6, 0.35, "Share of Earth's surface vs share of precipitation, % (satellite totals)", size=14, bold=True)
    K.chart(sl, 0.4, 1.85, 6.6, 4.1, ["Land", "Ocean"],
            [("Share of Earth's surface", [area_land, area_ocean]),
             ("Share of precipitation", [land_share, ocean_share])],
            colors=[K.MG, K.ACC], fmt='0.0', legend=True)
    K.bullets(sl, 7.3, 1.45, 5.6, 4.5, [
        f"The ocean supplies {ocean_pct}% of the water that falls as rain and snow; {fmt(evap)} km3 evaporate from it each year",
        "Over 90% of ocean evaporation falls straight back into the sea; only about 10% is carried over land",
        f"Land is {area_land}% of the surface but gets 22-23% of precipitation: {fmt(p_land)} km3 against {fmt(p_ocean)} km3 over the ocean",
        f"Of the {fmt(p_land)} km3 on land, {fmt(run_off)} km3 runs to the ocean and {fmt(land_evap)} km3 evaporates back to the air ({fmt(run_off + land_evap)} km3 in total)",
        "The satellite total (520,000 km3) differs from the 505,000 km3 UCAR figure; both sources give the same land share",
    ], size=14, head="What the numbers mean")
    K.sowhat(sl, "So what: land's supply rides on a small share of ocean moisture carried inland, so shifts in temperature or circulation change who receives water.")

def slide_06(prs, F):
    sl = K.frame(prs, "Warmer air holds about 7% more vapor per degree, and river flows and land storage are already falling",
                 "Source: UN World Ocean Assessment ch. 4 (7% per degree C); NASA Science, 8 Feb 2022 (1.1 C warming); NOAA, The water cycle; WMO, State of Global Water Resources 2025, 10 Sep 2026. Chart values are compounded: 1.07^degrees minus 1.",
                 6, 7)
    temps = [1.1, 1.5, 2.0, 3.0]
    vals = [round((1.07 ** t - 1) * 100, 1) for t in temps]
    cats = ["+1.1 C (since late 1800s)", "+1.5 C", "+2.0 C", "+3.0 C"]
    K.tb(sl, 0.4, 1.4, 6.6, 0.35,
         "Extra water vapor the air can hold, % above the pre-warming level, by global warming",
         size=14, bold=True, color=K.NAVY)
    K.chart(sl, 0.4, 1.8, 6.6, 4.15, cats, [("Extra vapor capacity", vals)], fmt='0.0',
            point_colors=[K.ACC, K.NAVY, K.NAVY, K.NAVY], legend=False)
    K.bullets(sl, 7.3, 1.45, 5.6, 4.5, [
        "Warmer air stores more vapor, which NOAA links to droughts, heavy precipitation and hurricanes",
        "At the %.1f C of warming since the late 1800s, the air already holds about %.1f%% more vapor (arithmetic, left)" % (temps[0], vals[0]),
        "2025 was one of the driest years for river discharge in 35 years, and the past 7 years saw abnormal river flows (WMO)",
        "Water stored on land has decreased over the past 10 years (WMO)",
        "Asia and Africa had at least half of recorded water-related extreme events and over 80% of related deaths in five years (WMO)",
    ], size=14, head="What it means for supply")
    K.sowhat(sl, "So what: the loop is delivering water less evenly, so plan for heavier rain bursts and longer dry spells, not a steady supply.")

def slide_07(prs, F):
    sl = K.frame(prs, "Where pumping beats recharge, slow stores shrink, and farming is the largest draw on freshwater",
                 "Source: UNESCO, Statistics, 26 Feb 2024; Nature Scientific Reports, 11 Mar 2019 and 18 Apr 2026; USGS, A New Take on the Water Cycle, 4 Jan 2023; NOAA, The water cycle", 7, 7)
    K.tb(sl, 0.4, 1.45, 6.2, 0.4, ["Share of global freshwater withdrawals, % (approximate)"], size=14, bold=True)
    K.chart(sl, 0.4, 1.9, 6.2, 4.05,
            ["Agriculture", "Industry (just under 20)", "Domestic"],
            [("Share of withdrawals", [70, 20, 12])],
            fmt='0', horizontal=True, legend=False,
            point_colors=[K.ACC, K.GREY, K.GREY])
    K.bullets(sl, 6.9, 1.45, 6.0, 4.5, [
        "Agriculture takes roughly 70% of freshwater withdrawals, industry just under 20% and domestic use about 12% (UNESCO, 2024). Industry is plotted at 20.",
        "Groundwater supplies nearly 2 billion people and over 40% of the water used for irrigation (Nature Sci. Rep., 2019).",
        "Humans often pump groundwater faster than it recharges, which digs a cone of depression around the well (USGS, 2023).",
        "One studied coastal basin lost 30% of its recharge volume in 20 years. This is a local case, not a global total.",
        "Dams and rerouted rivers also change where water is stored (NOAA).",
    ], size=14, head="What the evidence shows")
    K.sowhat(sl, "So what: aquifers refill far more slowly than rain, so farming and groundwater use are where conservation counts first.")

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
