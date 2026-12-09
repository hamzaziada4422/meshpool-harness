import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- one dict of figures, all from the facts ----
F = dict(
    ocean=96.5, fresh=2.5, saline=0.9,
    ice=68.7, gw=30.1, surf=1.2, rivers=0.49,
    vapour=0.001, res_lo=8, res_hi=10, res_mid=9, wet_y=5, lake_y=17,
    air_stock=12900, evap_day=1170,
    plants=10, from_water=90, cc=7, mean_lo=1, mean_hi=3,
    unsafe=2, gw_dep_lo=100, gw_dep_hi=300, access=3,
    tropics=50, subtropics=30,
)
F['surface_all'] = round(F['fresh'] * F['surf'] / 100, 2)          # 0.03 % of all water, derived
F['wet_d'] = F['wet_y'] * 365                                      # days, derived
F['lake_d'] = F['lake_y'] * 365
F['x_wet'] = int(round(F['wet_d'] / F['res_mid'], -1))            # derived, 9-day midpoint
F['x_lake'] = int(round(F['lake_d'] / F['res_mid'], -1))
F['turn'] = int(round(F['air_stock'] / F['evap_day']))            # derived days
RES = "%d-%d days" % (F['res_lo'], F['res_hi'])
GAP = "%d%% against %d-%d%%" % (F['cc'], F['mean_lo'], F['mean_hi'])
USGS = "USGS Water Science School, 'Where is Earth's Water?'"


def slide_01(prs, F):
    K.cover(prs, "The water cycle: warming adds about %d%% more moisture per °C but only %d-%d%% more mean rain, so plan for heavier rain and uneven supply"
            % (F['cc'], F['mean_lo'], F['mean_hi']), "December 2026")


def slide_02(prs, F, n, total):
    sl = K.frame(prs, "Plan for heavier rain and uneven supply: warming adds about %d%% more moisture per °C but only %d-%d%% more mean rain"
                 % (F['cc'], F['mean_lo'], F['mean_hi']),
                 "Source: NOAA, 'The water cycle'; NASA Earth Observatory, 'The Water Cycle' (2010); IPCC AR6 WGI Chapter 8; science.gov residence-time studies", n, total)
    K.tb(sl, 0.4, 1.4, 12.5, 0.35, ["Answer and the four findings behind it, with the base of each percentage"], size=14, bold=True)
    rows = [["Finding", "Number and base", "Why it makes extremes matter"],
            ["1  Fresh water is a thin slice", "%s%% of all water; %s%% of that freshwater is surface water" % (F['fresh'], F['surf']), "Little surface buffer when rain swings"],
            ["2  The air is a fast conveyor", "%s%% of all water, renewed in %s" % (F['vapour'], RES), "Rain responds quickly to a changed climate"],
            ["3  The cycle is a network", "At least six linked processes", "Many points where change can enter"],
            ["4  Warming loads the loop", "Moisture capacity +%d%% per °C; mean rain +%d-%d%%" % (F['cc'], F['mean_lo'], F['mean_hi']), "The gap shows up as heavy rain"],
            ["5  So plan for variability", "Floods and dry periods, not a uniform shift", "Heavier bursts, uneven distribution"]]
    K.table(sl, 0.4, 1.8, 12.5, [3.7, 4.8, 4.0], rows, rowh=0.7, size=14, hl={5})
    K.sowhat(sl, "So what: the recommendation is to plan for variability; mean rain barely moves, but its delivery does.")


def slide_03(prs, F, n, total):
    sl = K.frame(prs, "Only %s%% of Earth's water is fresh, and just %s%% of that fresh water is on the surface" % (F['fresh'], F['surf']),
                 "Source: %s; NOAA, 'The water cycle'; IPCC AR6 WGI Ch.8; World Bank Atlas. Ocean share 96.5%% (NOAA, NASA); IPCC gives 96.6%%, NOAA text 97%%. Sums to about 100%% after rounding." % USGS, n, total)
    K.tb(sl, 0.4, 1.4, 7.4, 0.35, ["Share of ALL water, % (base: all water on Earth)"], size=14, bold=True)
    K.chart(sl, 0.4, 1.75, 7.4, 1.85, ["All water"],
            [("Oceans", [F['ocean']]), ("Fresh water", [F['fresh']]), ("Other saline", [F['saline']])],
            colors=[K.MG, K.ACC, K.GREY], fmt='0.0', stacked=True, horizontal=True, legend=True)
    K.tb(sl, 0.4, 3.75, 7.4, 0.35, ["Share of FRESHWATER, % (base: the %s%% that is fresh)" % F['fresh']], size=14, bold=True)
    K.chart(sl, 0.4, 4.1, 7.4, 1.85, ["Freshwater"],
            [("Glaciers and ice caps", [F['ice']]), ("Groundwater", [F['gw']]), ("Surface and other", [F['surf']])],
            colors=[K.MG, K.NAVY, K.ACC], fmt='0.0', stacked=True, horizontal=True, legend=True)
    K.bullets(sl, 8.0, 1.4, 4.9, 4.55, [
        "Surface and other fresh water is %.2f%% of all water (derived: %s%% x %s%%)" % (F['surface_all'], F['fresh'], F['surf']),
        "Less than %d%% of freshwater is easily accessible (IPCC AR6)" % F['access'],
        "Groundwater is drawn down by about %d-%d km3 a year, an estimate with wide uncertainty (IPCC AR6)" % (F['gw_dep_lo'], F['gw_dep_hi']),
        "Over %d billion people lack safe drinking water (World Bank)" % F['unsafe']], size=14, head="What it means")
    K.sowhat(sl, "So what: scarcity is about access, not volume; with so thin a surface slice, swings in rain hit supply hard.")


def slide_04(prs, F, n, total):
    sl = K.frame(prs, "The air holds %s%% of Earth's water yet renews it in %s, about %d times faster than lakes" % (F['vapour'], RES, F['x_lake']),
                 "Source: NASA Earth Observatory, 'The Water Cycle' (2010); science.gov residence-time studies; NOAA Northwest River Forecast Center, 'Water Cycle'; USGS, 'How Much Water is There on Earth?'. Years x 365 and ratios derived, using 9 days for air.", n, total)
    K.tb(sl, 0.4, 1.4, 7.4, 0.35, ["Residence time of water, days (air about 9; wetlands 5 years; lakes 17 years)"], size=14, bold=True)
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["Atmosphere", "Wetlands", "Lakes"],
            [("Days", [F['res_mid'], F['wet_d'], F['lake_d']])],
            fmt='#,##0', legend=False, point_colors=[K.ACC, K.MG, K.MG])
    K.bullets(sl, 8.0, 1.4, 4.9, 4.55, [
        "Research confirms %s as the global mean for air moisture; one study derives 8.9 days" % RES,
        "Wetlands turn over about %d times and lakes about %d times more slowly (derived)" % (F['x_wet'], F['x_lake']),
        "Check: %s km3 in the air over %s km3 a day evaporating or transpiring is about %d days (derived)" % (format(F['air_stock'], ','), format(F['evap_day'], ','), F['turn']),
        "Water that fell in Iowa could fall as snow in California a century later (NASA)"], size=14, head="What it means")
    K.sowhat(sl, "So what: the sky replaces its water within days, so rainfall can respond to a warmer climate far faster than lakes or wetlands.")


def slide_05(prs, F, n, total):
    sl = K.frame(prs, "The water cycle is a network of at least six linked processes, not a two-step evaporate-and-rain loop",
                 "Source: NOAA, 'The water cycle'; 360library, 'Common Misconceptions About Water Cycle'; NASA Earth Observatory, 'The Water Cycle' (2010)", n, total)
    stages = [("Ocean store", "%s%% of all water" % F['ocean']),
              ("Evaporation", "Nearly %d%% of air moisture" % F['from_water']),
              ("Condensation", "Vapour forms clouds"),
              ("Precipitation", "Rain or snow"),
              ("Runoff, infiltration", "Over land, into soil"),
              ("Groundwater flow", "Water returns to the sea")]
    box = (0.4, 1.45, 7.4, 4.5)
    if K.library(sl, 'cycle', stages, box=box) is None:
        K.cycle(sl, *box, stages)
    rows = [["Process", "What it does"],
            ["Evaporation", "Oceans, lakes, rivers feed the air"],
            ["Transpiration", "Plants supply most of the other ~%d%%" % F['plants']],
            ["Sublimation", "Ice and snow turn to vapour"],
            ["Condensation", "Vapour becomes clouds"],
            ["Precipitation", "Rain or snow falls"],
            ["Runoff", "Water runs into rivers"],
            ["Infiltration", "Water seeps into soil"],
            ["Groundwater flow", "Water moves below ground"]]
    K.table(sl, 8.0, 1.45, 4.9, [1.8, 3.1], rows, rowh=0.5, size=14)
    K.sowhat(sl, "So what: every route stores, delays or moves water, so warming can change supply at many points, not one.")


def slide_06(prs, F, n, total):
    sl = K.frame(prs, "Air gains about %d%% more moisture per °C but mean rain only %d-%d%%, so rain comes in heavier bursts and unevenly"
                 % (F['cc'], F['mean_lo'], F['mean_hi']),
                 "Source: IPCC AR6 WGI Chapter 8 (moisture ~7% per °C; daily precipitation near that rate; mean precipitation 1-3% per °C; RCP8.5 regional change by 2100, read from the chapter text); science.gov, IPCC AR5 summary", n, total)
    K.tb(sl, 0.4, 1.4, 7.4, 0.35, ["Increase per 1°C of warming, %"], size=14, bold=True)
    K.chart(sl, 0.4, 1.75, 7.4, 4.2, ["Air moisture capacity", "Mean rain, upper end", "Mean rain, lower end"],
            [("Per 1°C", [F['cc'], F['mean_hi'], F['mean_lo']])],
            fmt='0', legend=False, point_colors=[K.ACC, K.MG, K.MG])
    K.bullets(sl, 8.0, 1.4, 4.9, 4.55, [
        "Daily precipitation is expected to rise close to the %d%% capacity rate, so heavy rain intensifies" % F['cc'],
        "Under RCP8.5 by 2100, tropical and polar rain could rise by more than %d%% and large subtropical areas fall by about %d%%" % (F['tropics'], F['subtropics']),
        "AR5 expects more evaporation and dry periods and water redistributed on land",
        "Flood location, frequency and severity are already changing; 1.5°C brings smaller rises than 2°C"], size=14, head="What it means")
    K.sowhat(sl, "So what: the %d%% against %d-%d%% gap means the change arrives as extremes and redistribution, not a uniformly wetter world." % (F['cc'], F['mean_lo'], F['mean_hi']))


def slide_07(prs, F, n, total):
    sl = K.frame(prs, "Plan for heavier rain and uneven supply: the %d%% against %d-%d%% gap is the number to carry away" % (F['cc'], F['mean_lo'], F['mean_hi']),
                 "Source: IPCC AR6 WGI Chapter 8; IPCC AR5 via science.gov; World Bank Atlas of Global Development; USGS, 'Where is Earth's Water?'", n, total)
    K.kpi_cards(sl, 0.4, 1.4, 12.5, [
        ("+%d%%" % F['cc'], "air moisture capacity per °C", "near-surface air"),
        ("+%d-%d%%" % (F['mean_lo'], F['mean_hi']), "global mean rain per °C", "global mean"),
        ("%d bn" % F['unsafe'], "people lack safe drinking water", "World Bank Atlas"),
    ], h=1.15)
    rows = [["What to plan for", "Evidence", "Status"],
            ["Heavier rain bursts and flooding", "Capacity +%d%% against mean rain +%d-%d%% per °C" % (F['cc'], F['mean_lo'], F['mean_hi']), "Act now"],
            ["Uneven supply and dry periods", "Subtropics could dry; AR5 expects more dry periods", "Size varies by region"],
            ["Water as an access question", "Under %d%% of freshwater is easily accessible" % F['access'], "Act now"],
            ["Groundwater use", "Depletion about %d-%d km3 a year" % (F['gw_dep_lo'], F['gw_dep_hi']), "Wide uncertainty"],
            ["Limiting warming to 1.5°C", "Heavy rain and dryness indices rise less than at 2°C", "Smaller rise"],
            ["Land cover and supply", "Effect of forests and soils on supply is not sized", "Confirm first"]]
    K.table(sl, 0.4, 2.7, 12.5, [4.2, 6.0, 2.3], rows, rowh=0.47, size=14, hl={1})
    K.sowhat(sl, "So what: prepare for floods and dry spells rather than a uniform shift, and confirm land-cover effects before relying on them.")


prs = K.new_prs()
slide_01(prs, F)
for i, fn in enumerate([slide_02, slide_03, slide_04, slide_05, slide_06, slide_07]):
    fn(prs, F, i + 2, 7)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])