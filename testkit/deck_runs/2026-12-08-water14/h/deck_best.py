import os, sys, math
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.enum.text import PP_ALIGN

# ---- one dict of figures, all from the facts ----
F = dict(ocean=96.5, fresh=2.5, saline=0.9, ice=68.7, gw=30.1, surf=1.2,
         lakes=20.9, rivers=0.49, evap=505000, evap_o=434000, rain=505000, rain_o=398000,
         ro_lo=38500, ro_hi=44200, atm_days=9, ocean_yr=3200, conv=1000,
         temp=1.43, vap=7, scarce=4, steps=3, procs=9)
F['rain_l'] = F['rain'] - F['rain_o']            # 107,000 derived
F['evap_l'] = F['evap'] - F['evap_o']            # 71,000 derived
F['net'] = F['evap_o'] - F['rain_o']             # 36,000 net ocean to land, derived
F['rain_o_pct'] = round(100 * F['rain_o'] / F['rain'])  # 79
F['gw_x'] = round(F['gw'] / F['surf'])           # 25
F['frac_all'] = F['fresh'] * F['surf'] / 100     # 0.03% of all water, derived
F['ev_pct'] = 86                                 # quoted: 86% of global evaporation is over the ocean
TOTAL = 7
k = lambda v: f"{v/1000:,.0f}"

def slide_01(prs, F):
    K.cover(prs, "The water cycle runs on clocks from 9 days to millions of years, so slow water is not renewable",
            "December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, "Water is mostly out of reach and moves on very different clocks, so refill speed decides what is usable",
                 "Source: NOAA, The water cycle; NASA GPM, Water cycle; EVS Institute, Water's residence time (12 Dec 2025)", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['fresh']}%", "of Earth's water is fresh", f"{F['ice']}% of that is ice and glaciers"),
        (f"{F['procs']} vs {F['steps']}", "processes on NOAA's list vs steps in the classroom circle", "the land side is the complex one"),
        (f"{F['atm_days']} days", "in the air, versus up to millions of years in deep aquifers", "residence time, average per reservoir")], h=1.2)
    pts = [f"Access: only {F['fresh']}% of all water is fresh and {F['ice']}% of that is frozen, so usable surface water is a sliver; scarcity is about access and timing, not a planet short of water.",
           "Complexity: NOAA's arrows run well beyond evaporation, condensation and precipitation; runoff, infiltration, groundwater flow, transpiration, sublimation and deposition act on land, where people live.",
           f"Clocks: water stays about {F['atm_days']} days in the air but thousands to millions of years in deep aquifers; fossil groundwater is non-renewable on any human planning horizon."]
    for i, t in enumerate(pts):
        y = 2.95 + i * 1.0
        K.badge(sl, 0.4, y + 0.1, 0.5, str(i + 1))
        K.tb(sl, 1.1, y, 11.8, 0.7, [t], size=14)
    K.sowhat(sl, "So what: the circle is a map legend; ask how fast each store refills before counting on it.")

def slide_03(prs, F):
    sl = K.frame(prs, f"Only {F['fresh']}% of Earth's water is fresh, and {F['ice']}% of that sits in glaciers and ice caps",
                 "Source: NOAA, The water cycle (three-part breakdown of Earth's water); derived figures are arithmetic on those shares", 3, TOTAL)
    K.tb(sl, 0.4, 1.45, 4.1, 0.35, ["All water, % of total"], size=14, bold=True)
    K.chart(sl, 0.4, 1.85, 4.1, 3.95, ["Oceans", "Fresh", "Other saline"], [("All water", [F['ocean'], F['fresh'], F['saline']])],
            colors=[K.NAVY], fmt='0.0', point_colors=[K.MG, K.ACC, K.MG], legend=False)
    K.tb(sl, 4.7, 1.45, 4.1, 0.35, ["Freshwater only, % of fresh"], size=14, bold=True)
    K.chart(sl, 4.7, 1.85, 4.1, 3.95, ["Ice, glaciers", "Groundwater", "Surface, other"], [("Freshwater", [F['ice'], F['gw'], F['surf']])],
            colors=[K.NAVY], fmt='0.0', point_colors=[K.ACC, K.NAVY, K.MG], legend=False)
    K.bullets(sl, 9.1, 1.45, 3.8, 4.5, [
        f"Fresh is {F['fresh']}% of all water; the other 97.4% is salty (oceans {F['ocean']}%, other saline {F['saline']}%)",
        f"Groundwater, {F['gw']}% of fresh, is {F['gw_x']} times the {F['surf']}% 'surface and other' slice (30.1 / 1.2)",
        f"Surface and other freshwater is about {F['frac_all']:.2f}% of all water (2.5% x 1.2%, derived)",
        f"Within that slice lakes are {F['lakes']}% and rivers only {F['rivers']}%"], size=14, head="What it means")
    K.sowhat(sl, "So what: the planet has water; the scarce part is the unfrozen, reachable sliver.")

def slide_04(prs, F):
    sl = K.frame(prs, "The classroom circle shows three steps, but NOAA's own list names at least nine processes",
                 "Source: NOAA, The water cycle; NASA GPM, NASA Earth Science: Water Cycle", 4, TOTAL)
    K.tb(sl, 0.4, 1.45, 7.6, 0.3, ["Processes on NOAA's list; shaded rows are missing from the classroom circle"], size=14, bold=True)
    rows = [["Process", "In the circle", "Where it acts"],
            ["Evaporation", "Yes", "Oceans and lakes"], ["Condensation", "Yes", "Forms clouds"],
            ["Precipitation", "Yes", "Rain or snow"], ["Runoff", "No", "Land and mountains to rivers"],
            ["Infiltration, percolation", "No", "Into soil"], ["Groundwater flow", "No", "Underground"],
            ["Plant uptake, transpiration", "No", "Vegetation"], ["Sublimation", "No", "Ice and snow"],
            ["Deposition", "No", "Vapor to solid"]]
    K.table(sl, 0.4, 1.8, 7.6, [3.2, 1.5, 2.9], rows, rowh=0.4, size=14, hl={4, 5, 6, 7, 8, 9})
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Six of the nine processes happen on land or ice, which the circle leaves out",
        "NASA calls the land side 'considerably more complex': storage in soil, lakes, streams, groundwater and polar ice, plus use by plants and people",
        "NOAA calls the circle 'a useful model' but says the reality is 'much more complicated'",
        "Counter-view: the circle is enough. We keep it as the opening and add one idea, residence time"], size=14, head="What it means")
    K.sowhat(sl, "So what: expect the complexity, and the human impact, on the land side.")

def slide_05(prs, F):
    sl = K.frame(prs, "Water leaves the sea as vapor, crosses to land, and returns through rivers and groundwater",
                 "Source: NASA GPM, Water cycle (five components); Wikipedia, Water cycle, Rain, List of rivers by discharge (not yet checked against NASA or USGS); land figures derived", 5, TOTAL)
    K.cycle(sl, 0.4, 1.45, 5.9, 4.55, [("Evaporation", "ocean and land"), ("Vapor transport", "by the atmosphere"),
            ("Precipitation", "ocean and land"), ("Net transport", "atmosphere, land and sea"),
            ("Return flow", "fresh water to sea")], center="Ocean")
    K.tb(sl, 6.5, 1.45, 3.4, 0.55, ["Annual flux, thousand km3 per year"], size=14, bold=True)
    K.chart(sl, 6.5, 2.0, 3.4, 3.95, ["Evaporation", "Precipitation"],
            [("Ocean", [F['evap_o'] / 1000, F['rain_o'] / 1000]), ("Land (derived)", [F['evap_l'] / 1000, F['rain_l'] / 1000])],
            colors=[K.ACC, K.MG], fmt='0', legend=True)
    K.bullets(sl, 10.1, 1.45, 2.8, 4.6, [
        f"Ocean supplies {F['ev_pct']}% of evaporation ({k(F['evap_o'])} of {k(F['evap'])})",
        f"It takes {F['rain_o_pct']}% of rain ({k(F['rain_o'])}); land gets {k(F['rain_l'])}",
        f"Net {k(F['net'])} moves to land; runoff is {F['ro_lo']/1000:.1f}-{F['ro_hi']/1000:.1f}"], size=14, head="Fluxes")
    K.sowhat(sl, "So what: land rainfall is ocean vapor, so atmosphere changes reach everyone's rain; flux totals are open to a NASA or USGS check.")

def slide_06(prs, F):
    sl = K.frame(prs, "Water stays about 9 days in the air and a few days in rivers, but up to millions of years in deep aquifers",
                 "Source: EVS Institute, Water's residence time (12 Dec 2025); Wikipedia, Marine biogeochemical cycles; NOAA, The water cycle", 6, TOTAL)
    K.tb(sl, 0.4, 1.45, 7.8, 0.3, ["Average residence time, years, log scale (each gridline is 100 times longer)"], size=14, bold=True)
    x0, pw, lo, hi = 3.5, 4.6, -3, 6
    X = lambda v: x0 + (math.log10(v) - lo) / (hi - lo) * pw
    d = lambda n: n / 365.25
    data = [("Rivers", "a few days", 1e-3, d(3), K.NAVY), ("Atmosphere", "about 9 days", 1e-3, d(9), K.ACC),
            ("Fresh groundwater", "hundreds to thousands of years", 100, 10000, K.NAVY),
            ("Ocean", "about 3,200 years", 3000, 3230, K.NAVY),
            ("Deep confined aquifers", "thousands to millions of years", 1000, 1e6, K.ACC)]
    for i, (n, t, a, b, c) in enumerate(data):
        y = 1.85 + i * 0.7
        K.tb(sl, 0.4, y - 0.05, 3.0, 0.6, [[(n, True, K.NAVY)], t], size=14)
        w = max(X(b) - X(a), 0.06)
        K.rect(sl, X(a), y + 0.05, w, 0.4, c)
    for e in (-2, 0, 2, 4, 6):
        xx = x0 + (e - lo) / (hi - lo) * pw
        K.rect(sl, xx, 1.85, 0.01, 3.5, K.LG)
        K.tb(sl, xx - 0.45, 5.4, 0.9, 0.3, [{-2: "0.01 yr", 0: "1 yr", 2: "100 yr", 4: "10,000 yr", 6: "1m yr"}[e]], size=11, align=PP_ALIGN.CENTER)
    K.tb(sl, 0.4, 5.72, 7.8, 0.35, ["Plotting assumptions: rivers at 3 days; groundwater 100-10,000 yr and aquifers 1,000-1,000,000 yr are round readings of the wording; ocean 3,000-3,230 yr."], size=10)
    K.bullets(sl, 8.4, 1.45, 4.5, 4.55, [
        "Rivers turn over in a few days, so they follow every rainfall event and season",
        f"Rivers are only {F['rivers']}% of surface and other freshwater, yet carry the flow people rely on because they refill fast",
        "Shallow gravel aquifers cycle water in days; deep confined ones hold it for thousands to millions of years",
        f"Water on the ocean's Global Conveyer Belt can take up to {F['conv']:,} years to complete a circuit"], size=14, head="What it means")
    K.sowhat(sl, "So what: size matters less than clock speed; fast stores are a flow to live on, slow stores are a stock.")

def slide_07(prs, F):
    sl = K.frame(prs, "Fossil groundwater is non-renewable on any human horizon, so drawing it down is mining, not use",
                 "Source: EVS Institute, Water's residence time, citing UNESCO (12 Dec 2025); WMO State of the Global Climate 2025; IPCC AR6 via Wikipedia, Water vapor and Water scarcity", 7, TOTAL)
    K.tb(sl, 0.4, 1.45, 8.0, 0.3, ["Store, residence time and whether it refills within a human lifetime"], size=14, bold=True)
    rows = [["Store", "Residence time", "Refills?"],
            ["Rivers", "a few days", "Each rainfall"], ["Atmosphere", "about 9 days", "Continually"],
            ["Shallow gravel aquifer", "days", "Within days"], ["Fresh groundwater", "hundreds to thousands of years", "Over centuries"],
            ["Deep confined aquifer", "thousands to millions of years", "No"], ["Fossil groundwater", "thousands to millions of years", "No"]]
    K.table(sl, 0.4, 1.8, 8.0, [2.7, 3.5, 1.8], rows, rowh=0.4, size=14, hl={5, 6})
    K.bullets(sl, 0.4, 4.7, 8.0, 1.35, [
        "UNESCO: fossil groundwater infiltrated thousands to millions of years ago and has been stored since",
        "Fast stores respond within days; slow stores do not refill on a human timescale",
        "This spread is why a simple circle misleads about scarcity"], size=14)
    K.tb(sl, 8.7, 1.45, 4.2, 0.3, ["Pressure is already here"], size=14, bold=True)
    cards = [(f"{F['temp']} °C", "above 1850-1900 baseline, 2025", "WMO"),
             (f"about {F['vap']}%", "more water vapor per 1 °C of warming", "IPCC AR6, medium confidence"),
             (f"{F['scarce']} billion", "people face severe scarcity at least one month a year", "Regional rain effects not in sources")]
    for i, c in enumerate(cards):
        K.kpi_cards(sl, 8.7, 1.8 + i * 1.45, 4.2, [c], h=1.15)
    K.sowhat(sl, "So what (our framing): live on fast stores, treat fossil groundwater as a one-off stock; regional rain effects need an IPCC check.")

prs = K.new_prs()
K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])