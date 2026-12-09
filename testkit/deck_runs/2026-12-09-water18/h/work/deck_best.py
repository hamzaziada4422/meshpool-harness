import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- one dict of figures, all from the facts ----
F = dict(
    ocean=96.5, fresh=2.5, saline=0.9,
    ice=68.7, gw=30.1, surf=1.2, rivers_of_surf=0.49,
    vapour=0.001, res_lo=8, res_hi=10, res_mid=9, wet_y=5, lake_y=17,
    from_water=90, cc=7, mean_lo=1, mean_hi=3,
    unsafe=2, sea_cm=17, gw_dep_lo=100, gw_dep_hi=300,
)
F['surface_all'] = F['fresh'] * F['surf'] / 100                              # % of all water, derived
F['ratio_w'] = int(round(F['wet_y'] * 365 / F['res_mid'], -2))                # derived, 9-day midpoint
F['ratio_l'] = int(round(F['lake_y'] * 365 / F['res_mid'], -2))
RES = "%d-%d days" % (F['res_lo'], F['res_hi'])

SRC_USGS = "USGS Water Science School, 'Where is Earth's Water?' and 'How Much Water is There on Earth?'"


def slide_01(prs, F):
    K.cover(prs, "The water cycle: %s%% of Earth's water is fresh, and warming is loading the loop toward extremes" % F['fresh'],
            "December 2026",
            sections=["Where Earth's water is: %s%% fresh, %s%% of that surface water" % (F['fresh'], F['surf']),
                      "How fast the air renews its water: %s" % RES,
                      "The cycle as a network of at least six linked processes",
                      "Warming: about %d%% more moisture per °C against %d-%d%% more mean rain" % (F['cc'], F['mean_lo'], F['mean_hi']),
                      "What to plan for: floods and dry spells"])


def slide_02(prs, F, n, total):
    sl = K.frame(prs, "Plan for floods and dry spells: warming loads the water cycle toward extremes, and little of Earth's water is fresh",
                 "Source: IPCC AR6 WGI Chapter 8; NOAA, 'The water cycle'; NASA Earth Observatory, 'The Water Cycle' (2010); science.gov residence-time studies", n, total)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("~%d%% vs %d-%d%%" % (F['cc'], F['mean_lo'], F['mean_hi']), "air moisture capacity against mean rainfall", "gain per 1°C of warming"),
        ("%s%%" % F['fresh'], "of all water is fresh", "base: all water on Earth"),
    ], h=1.15)
    rows = [["Point", "Proof and page"],
            ["1  Plan for floods and dry spells", "Capacity rises ~%d%% per °C, mean rain only %d-%d%% (page 6)" % (F['cc'], F['mean_lo'], F['mean_hi'])],
            ["2  Warming loads extremes", "Flood location, frequency and severity are already changing (page 6)"],
            ["3  The cycle is a network", "Six or more linked processes, each stores, delays or moves water (page 5)"],
            ["4  The air is a conveyor", "About %s%% of water, renewed in %s (page 4)" % (F['vapour'], RES)],
            ["5  Fresh water is a thin slice", "%s%% of all water; %s%% of that is surface and other fresh water (page 3)" % (F['fresh'], F['surf'])]]
    K.table(sl, 0.4, 2.8, 12.5, [4.0, 8.5], rows, rowh=0.5, size=14, hl={1})
    K.sowhat(sl, "So what: the answer is to plan for variability, not a uniform shift; mean rain barely moves but extremes do.")


def slide_03(prs, F, n, total):
    sl = K.frame(prs, "Only %s%% of Earth's water is fresh, and just %s%% of that fresh water is surface water" % (F['fresh'], F['surf']),
                 "Source: %s; NOAA, 'The water cycle'. Ocean share 96.5%% (NOAA, NASA); IPCC gives 96.6%%, NOAA text 97%%. Shares sum to about 100%% after rounding." % SRC_USGS, n, total)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("%s%%" % F['ocean'], "oceans", "share of all water"),
        ("%s%%" % F['fresh'], "fresh water", "share of all water"),
        ("%s%%" % F['saline'], "other saline water", "share of all water"),
    ], h=1.15)
    K.tb(sl, 0.4, 2.75, 5.8, 0.35, ["Share of freshwater, % (base: freshwater)"], size=14, bold=True)
    K.chart(sl, 0.4, 3.1, 5.8, 2.85, ["Glaciers and ice caps", "Groundwater"], [("Freshwater", [F['ice'], F['gw']])],
            fmt='0.0', horizontal=True, legend=False, point_colors=[K.MG, K.NAVY])
    K.kpi_cards(sl, 6.5, 2.75, 6.4, [
        ("%.2f%%" % F['surface_all'], "of all water is surface and other fresh water", "derived: %s%% x %s%% of freshwater" % (F['fresh'], F['surf'])),
    ], h=1.15)
    K.bullets(sl, 6.5, 4.05, 6.4, 1.9, [
        "Bases differ: cards are shares of all water, bars shares of freshwater; surface and other is %s%% of freshwater" % F['surf'],
        "Rivers are %s%% of surface freshwater, a share of a share" % F['rivers_of_surf'],
        "Scarcity is about access, so the cycle that refills the surface slice matters"], size=14)
    K.sowhat(sl, "So what: nearly all fresh water is ice or underground, so the thin surface slice depends on the cycle refilling it.")


def slide_04(prs, F, n, total):
    sl = K.frame(prs, "The atmosphere is a fast conveyor, not a store: a thousandth of 1%% of water, replaced every %s" % RES,
                 "Source: NASA Earth Observatory, 'The Water Cycle' (2010); science.gov residence-time studies (global mean 8-10 days; 8.9 days); NOAA Northwest River Forecast Center, 'Water Cycle'. Ratios derived using 9 days.", n, total)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("%s%%" % F['vapour'], "of all water is vapour", "base: all water on Earth"),
        (RES, "global mean residence time of air moisture", "research confirms the traditional estimate"),
        ("~%d%%" % F['from_water'], "of atmospheric moisture is evaporated", "from oceans, seas, lakes, rivers"),
    ], h=1.15)
    K.tb(sl, 0.4, 2.75, 5.6, 0.35, ["Residence time of water, years"], size=14, bold=True)
    K.chart(sl, 0.4, 3.1, 5.6, 2.85, ["Wetlands", "Lakes"], [("Years", [F['wet_y'], F['lake_y']])],
            fmt='0', horizontal=True, legend=False, point_colors=[K.MG, K.NAVY])
    K.bullets(sl, 6.3, 2.75, 6.6, 3.2, [
        "Air water turns over in %s; wetlands take about %d years and lakes about %d years" % (RES, F['wet_y'], F['lake_y']),
        "That is about %d times slower for wetlands and %d times for lakes (derived, taking %d days for air)" % (F['ratio_w'], F['ratio_l'], F['res_mid']),
        "Plants supply most of the remaining %d%% of atmospheric moisture, so land and sea both feed the sky" % (100 - F['from_water']),
        "How much plant cover changes rainfall is not yet quantified"], size=14, head="What it means")
    K.sowhat(sl, "So what: rain is replaced within days, so the sky passes on a changed climate faster than lakes or wetlands can.")


def slide_05(prs, F, n, total):
    sl = K.frame(prs, "The water cycle is a network of at least six linked processes, not a two-step evaporate-and-rain loop",
                 "Source: NOAA, 'The water cycle'; 360library, 'Common Misconceptions About Water Cycle'; NASA Earth Observatory, 'The Water Cycle' (2010); science.gov residence-time studies", n, total)
    stages = [("Oceans and lakes", "%s%% of all water is ocean" % F['ocean']),
              ("Evaporation", "Water becomes vapour"),
              ("Condensation", "Vapour forms clouds"),
              ("Precipitation", "Rain or snow"),
              ("Runoff and infiltration", "Over land and into soil"),
              ("Rivers and groundwater flow", "Water returns to the sea")]
    box = (0.4, 1.45, 7.4, 4.5)
    if K.library(sl, 'cycle', stages, box=box) is None:
        K.cycle(sl, *box, stages)
    rows = [["Side route", "Evidence"],
            ["Transpiration", "Plants release vapour; about %d days in the air" % F['res_mid']],
            ["Sublimation", "Ice and snow turn straight to vapour (NOAA)"]]
    K.table(sl, 8.0, 1.45, 4.9, [1.7, 3.2], rows, rowh=0.7, size=14)
    K.bullets(sl, 8.0, 3.7, 4.9, 2.25, [
        "Myth: only evaporation and condensation; reality: plants and soils are part of it",
        "Runoff feeds the oceans; sea level rose about %d cm in the twentieth century" % F['sea_cm'],
        "Each process stores, delays or moves water"], size=14)
    K.sowhat(sl, "So what: the routes are linked, but how far land cover changes supply is not yet quantified.")


def slide_06(prs, F, n, total):
    sl = K.frame(prs, "Air holds about %d%% more moisture per °C but mean rain rises only %d-%d%%, so warming shows up as heavier storms and longer dry gaps"
                 % (F['cc'], F['mean_lo'], F['mean_hi']),
                 "Source: IPCC AR6 WGI Chapter 8 (about 7% per °C moisture capacity; daily precipitation expected to rise close to that rate; global mean precipitation 1-3% per °C)", n, total)
    K.tb(sl, 0.4, 1.45, 7.4, 0.35, ["Increase per 1°C of warming, %"], size=14, bold=True)
    K.chart(sl, 0.4, 1.8, 7.4, 4.15, ["Moisture capacity", "Mean rain, upper end", "Mean rain, lower end"],
            [("Per 1°C", [F['cc'], F['mean_hi'], F['mean_lo']])],
            fmt='0', legend=False, point_colors=[K.ACC, K.MG, K.MG])
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Daily precipitation is expected to rise close to the %d%% per °C capacity rate" % F['cc'],
        "Mean rain rises only %d-%d%% per °C, so expect redistribution, not a uniformly wetter world" % (F['mean_lo'], F['mean_hi']),
        "Climate change already alters the location, frequency and severity of flooding",
        "Heavy rain and dryness indices rise less at 1.5°C than at 2°C"], size=14, head="What it means")
    K.sowhat(sl, "So what: the gap between %d%% and %d-%d%% is why the change arrives as extremes, floods and dry spells." % (F['cc'], F['mean_lo'], F['mean_hi']))


def slide_07(prs, F, n, total):
    sl = K.frame(prs, "Plan for floods and dry spells: warmer air delivers rain in heavier bursts, not evenly (+%d%% moisture per °C against +%d-%d%% mean rain)"
                 % (F['cc'], F['mean_lo'], F['mean_hi']),
                 "Source: IPCC AR6 WGI Chapter 8 (moisture, precipitation, groundwater depletion); World Bank Atlas of Global Development (safe drinking water)", n, total)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("+%d%%" % F['cc'], "moisture capacity per °C", "air, near surface"),
        ("+%d-%d%%" % (F['mean_lo'], F['mean_hi']), "global mean rain per °C", "global mean"),
        ("%d bn" % F['unsafe'], "people lack safe drinking water", "World Bank Atlas"),
        ("%d-%d km3" % (F['gw_dep_lo'], F['gw_dep_hi']), "groundwater depleted a year", "estimate, wide uncertainty"),
    ], h=1.15)
    rows = [["Action for a general reader", "Evidence", "Status"],
            ["Expect both floods and dry spells", "Capacity +%d%% against mean rain +%d-%d%% per °C" % (F['cc'], F['mean_lo'], F['mean_hi']), "Act now"],
            ["Treat water as an access question", "%s%% of water is fresh; %d billion lack safe drinking water" % (F['fresh'], F['unsafe']), "Act now"],
            ["Watch groundwater use", "Depletion about %d-%d km3 a year" % (F['gw_dep_lo'], F['gw_dep_hi']), "Range is wide"],
            ["Favour limiting warming to 1.5°C", "Heavy rain and dryness indices rise less than at 2°C", "Act now"],
            ["Check land cover and supply claims", "Effect of forests and soils on supply is not yet sized", "Research needed"]]
    K.table(sl, 0.4, 2.8, 12.5, [4.2, 6.1, 2.2], rows, rowh=0.5, size=14, hl={1})
    K.sowhat(sl, "So what: mean rain barely moves, so the risk is variability; confirm land-cover effects before relying on them.")


prs = K.new_prs()
slide_01(prs, F)
for i, fn in enumerate([slide_02, slide_03, slide_04, slide_05, slide_06, slide_07]):
    fn(prs, F, i + 2, 7)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])