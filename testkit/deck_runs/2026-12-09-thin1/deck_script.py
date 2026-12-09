import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()
TOTAL = 7

# ---- Figures dict (all from the facts; arithmetic done here) ----
F = dict(
    ocean=96.5, fresh=2.5, other_saline=0.9,
    ice=68.7, gw=30.1, surf=1.2,
    gp_ice=69.0, lakes=20.9, soil=3.8, atm=3.0, swamp=2.6, rivers=0.49, living=0.26,
    vol_km3=1386, vol_mi3=332.5, water_cover=71,
    evap_share=90, transp_share=10, evap_km3_day=1170, evap_mi3_day=280,
    plant_use=1, plant_air=99, precip_mm=980,
    vapour_km3=12900, river_km3=2120,
    atm_days=8.9, atm_lo=8, atm_hi=10, atm_noaa=16, transp_days=9, evap_days=8,
    wet_yrs=5, lake_yrs=17, gw_yrs=1400,
    cc=7, mon_lo=3, mon_hi=5, mp_lo=1, mp_hi=3,
    slr_cm=17, heat_ocean=90,
    dep_lo=100, dep_hi=300, cv_lo=6, cv_hi=8, no_safe=2,
    col_mm=3240, egy_mm=18,
)
F['ice_gw'] = round(F['ice'] + F['gw'], 1)                 # 98.8
F['fresh_mkm3'] = round(F['vol_km3'] * F['fresh'] / 100)   # about 35 million km3

SRC_NASA = "NASA Science, The Water Cycle (2010)"
SRC_USGS = "USGS, How Much Water is There on Earth?"


def sub(sl, text, w=7.4):
    K.tb(sl, 0.4, 1.45, w, 0.35, [text], size=14, bold=True, color=K.NAVY)


def std(prs, n, title, src, subtitle, bullets, head, sowhat, chart_kw, cw=7.4):
    sl = K.frame(prs, title, src, n, TOTAL)
    sub(sl, subtitle, cw)
    K.chart(sl, 0.4, 1.8, cw, 4.15, **chart_kw)
    K.bullets(sl, 0.4 + cw + 0.3, 1.45, 12.93 - (0.4 + cw + 0.3), 4.5, bullets, size=14, head=head)
    K.sowhat(sl, sowhat)
    return sl


def slide_01(prs, F):
    K.cover(prs, "The water cycle: how Earth's water moves, where it sits and why it is changing",
            "An explainer for a general audience", footer="December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, "The water cycle is a loop of at least six linked processes, not just evaporation and condensation",
                 "Source: NASA Science, The Water Cycle (2010); NOAA, The water cycle; NOAA JetStream, The Hydrologic Cycle; USGS, How Much Water is There on Earth?; 360library.com", 2, TOTAL)
    stages = [
        ("Evaporation", f"Liquid to gas; supplies nearly {F['evap_share']}% of air moisture"),
        ("Condensation", "Vapour cools and forms clouds"),
        ("Precipitation", f"Rain or snow; about {F['precip_mm']} mm a year worldwide"),
        ("Runoff", "Water flows off land into rivers and on to the oceans"),
        ("Infiltration", "Water seeps into soil and feeds groundwater"),
        ("Transpiration", "Plants release most of the remaining 10%"),
    ]
    if not K.library(sl, 'cycle', stages, box=(0.4, 1.45, 7.4, 4.5)):
        K.cycle(sl, 0.4, 1.45, 7.4, 4.5, stages, center='Water cycle')
    K.bullets(sl, 8.1, 1.45, 4.83, 4.5, [
        f"Evaporation from oceans, lakes and rivers supplies nearly {F['evap_share']}% of atmospheric moisture; plants supply most of the other {F['transp_share']}%",
        f"About {F['evap_mi3_day']} mi3 ({F['evap_km3_day']:,} km3) of water evaporates or transpires into the air every day",
        f"Only {F['plant_use']}% of the water a plant draws up is used for growth; {F['plant_air']}% passes to the air",
        "Common myth: the cycle is only evaporation and condensation; runoff, infiltration and transpiration are equally part of it",
    ], size=14, head="What drives the loop")
    K.sowhat(sl, "So what: the cycle has no start or end; any change to one process, such as plant cover or runoff, shifts the others.")


def slide_03(prs, F):
    std(prs, 3, f"Oceans hold {F['ocean']}% of Earth's water, and only {F['fresh']}% is the freshwater life needs",
        f"Source: NOAA, The water cycle; USGS, Where is Earth's Water?; {SRC_USGS}; NASA (2010). Freshwater volume = {F['fresh']}% x {F['vol_km3']:,} million km3 (calculated). Shares may not sum to 100 because of rounding",
        "Share of all Earth's water, %",
        [f"Total water is about {F['vol_km3']:,} million km3 ({F['vol_mi3']} million mi3)",
         f"Freshwater is {F['fresh']}% of that, roughly {F['fresh_mkm3']} million km3 (calculated)",
         f"Water covers about {F['water_cover']}% of Earth's surface, yet over 96% of it is saline ocean",
         f"Only about a thousandth of 1% of all water is vapour in the atmosphere, yet it drives the cycle"],
        "What the numbers say",
        "So what: nearly all water is salty, so the cycle's job is to move a small fresh share around.",
        dict(cats=["Oceans", "Freshwater", "Other saline water"],
             series=[("Share of Earth's water", [F['ocean'], F['fresh'], F['other_saline']])],
             fmt='0.0', point_colors=[K.NAVY, K.ACC, K.MG], legend=False))


def slide_04(prs, F):
    std(prs, 4, f"Of the freshwater, {F['ice_gw']}% is ice or groundwater; only {F['surf']}% is surface water",
        f"Source: NOAA, The water cycle; USGS, Where is Earth's Water?; {SRC_USGS}. {F['ice_gw']}% = {F['ice']}% + {F['gw']}% (calculated)",
        "Share of all freshwater, %",
        [f"Surface water, the {F['surf']}% slice, serves most of life's needs",
         f"Within that slice, ground ice and permafrost are {F['gp_ice']}% and lakes {F['lakes']}%",
         f"Soil moisture {F['soil']}%, atmosphere {F['atm']}%, swamps and marshes {F['swamp']}%, living things {F['living']}%",
         f"Rivers are just {F['rivers']}% of surface freshwater, about {F['river_km3']:,} km3"],
        "Inside the surface slice",
        "So what: the water people see and use in lakes and rivers is a tiny fraction of the fresh supply.",
        dict(cats=["Glaciers and ice caps", "Groundwater", "Surface and other"],
             series=[("Share of freshwater", [F['ice'], F['gw'], F['surf']])],
             fmt='0.0', point_colors=[K.MG, K.NAVY, K.ACC], legend=False))


def slide_05(prs, F):
    std(prs, 5, f"Water leaves the air in about {F['transp_days']} days but can stay in groundwater for over {F['gw_yrs']:,} years",
        "Source: NOAA Northwest River Forecast Center, Water Cycle; science.gov, evaporation exceeds precipitation (residence time studies)",
        "Typical time water stays in each store, years (groundwater: can exceed)",
        [f"Global mean atmospheric residence time is {F['atm_days']} days; the traditional {F['atm_lo']} to {F['atm_hi']} day estimate holds",
         f"Evaporated water stays about {F['evap_days']} days, transpired water about {F['transp_days']} days",
         f"NOAA puts atmospheric renewal at {F['atm_noaa']} days; over the ocean it is about 2 days shorter than over land",
         f"Wetland water is replaced about every {F['wet_yrs']} years, lake water about every {F['lake_yrs']} years"],
        "Fast air, slow ground",
        "So what: groundwater drawn today is not replaced within a human lifetime.",
        dict(cats=["Wetlands", "Lakes", "Groundwater"],
             series=[("Residence time, years", [F['wet_yrs'], F['lake_yrs'], F['gw_yrs']])],
             fmt='#,##0', point_colors=[K.MG, K.MG, K.ACC], legend=False))


def slide_06(prs, F):
    std(prs, 6, f"Each 1°C of warming lets air hold about {F['cc']}% more moisture, so the cycle intensifies",
        "Source: IPCC AR6 WGI Chapter 8 (Water Cycle Changes); NASA (2010); NCAR/UCAR, The Water Cycle and Climate Change",
        "Change per 1°C of warming, % (low and high estimates)",
        ["Climate change is already altering the location, frequency and severity of flooding",
         "Heavy precipitation increases more at 2°C than at 1.5°C of warming",
         f"Global sea level rose about {F['slr_cm']} cm in the 20th century; over {F['heat_ocean']}% of excess heat since 1955 went into the ocean",
         "Mountain, Arctic and Greenland ice have shrunk dramatically over 100 years"],
        "What is already changing",
        "So what: a wetter atmosphere means heavier downpours and longer dry spells, so flood and drought risk both rise.",
        dict(cats=["Air moisture capacity", "Heavy daily rain", "Monsoon rainfall", "Global mean rainfall"],
             series=[("Low estimate", [F['cc'], F['cc'], F['mon_lo'], F['mp_lo']]),
                     ("High estimate", [F['cc'], F['cc'], F['mon_hi'], F['mp_hi']])],
             colors=[K.MG, K.ACC], fmt='0', legend=True))


def slide_07(prs, F):
    std(prs, 7, f"People now draw groundwater down by {F['dep_lo']} to {F['dep_hi']} km3 a year, and over {F['no_safe']} billion lack safe water",
        "Source: IPCC AR6 WGI Chapter 8 (Bierkens and Wada 2019; Scanlon et al. 2012); World Bank Atlas of Global Development; USGS, Precipitation and the Water Cycle",
        "Estimated groundwater depletion, km3 a year (low and high estimates)",
        ["Rising withdrawals, mainly for irrigation in drylands, drive the global depletion",
         f"California's Central Valley aquifer lost {F['cv_lo']} to {F['cv_hi']} km3 a year in 2006 to 2010",
         f"Rain is uneven: Colombia received {F['col_mm']:,} mm in 2017, Egypt only {F['egy_mm']} mm",
         f"Over {F['no_safe']} billion people still lack safe drinking water; GRACE satellite estimates carry uncertainty"],
        "Why access matters",
        "So what: the cycle is a closed loop, but supply is uneven, so slow groundwater stores need protecting first.",
        dict(cats=["World (global estimate)", "Central Valley, USA"],
             series=[("Low estimate", [F['dep_lo'], F['cv_lo']]),
                     ("High estimate", [F['dep_hi'], F['cv_hi']])],
             colors=[K.MG, K.ACC], fmt='0', legend=True))


for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    fn(prs, F)

print(K.lint(prs))
prs.save(os.environ['DECK_OUT'])