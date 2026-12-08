import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.enum.text import MSO_ANCHOR

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()
TOTAL = 7

# ---------- one dict of figures, all from the facts or arithmetic on them ----------
F = dict(
    fresh=2.5, ocean=96.5, ice_share=68, gw_share=30, rivers_lakes_frac="1/150th of one percent",
    air_days=9, air_days_noaa=16, gw_years=10000, lake_years_lo=17, lake_years_hi=100,
    soil_days_lo=30, soil_days_hi=60, precip_mm=980, precip_in=38.5,
    warm=1.1, warm_lo=0.95, warm_hi=1.20,
    agri=69, ind=19, house=12,
    oz_gal=128, oz_qt=32, oz_pt=16,
)
F['oz_ocean'] = 53 * F['oz_gal'] + F['oz_qt'] + F['oz_pt'] + 12          # 6,844
F['oz_ice'] = 1 * F['oz_gal'] + 12                                        # 140
F['oz_gw'] = F['oz_qt'] + 11.4                                            # 43.4
F['oz_air'] = F['oz_pt'] + 4.5                                            # 20.5
F['oz_lake'] = 0.5
F['oz_ice_gw'] = F['oz_ice'] + F['oz_gw']                                 # 183.4
F['lake_mult'] = int(round(F['oz_ice_gw'] / F['oz_lake'], -1))            # 370
F['ice_gw_pct'] = F['ice_share'] + F['gw_share']                          # 98
F['gw_days'] = F['gw_years'] * 365                                        # 3.65 million
F['mult_exact'] = F['gw_days'] / F['air_days']                            # 405,556
F['mult'] = int(round(F['mult_exact'], -5))                               # 400,000
F['mult16'] = int(round(F['gw_days'] / F['air_days_noaa'], -4))           # 230,000
F['lake_m_lo'] = int(round(F['lake_years_lo'] * 365 / F['air_days'], -1))  # 690
F['lake_m_hi'] = int(round(F['lake_years_hi'] * 365 / F['air_days'], -2))  # 4,100
F['soil_m_lo'] = int(round(F['soil_days_lo'] / F['air_days']))            # 3
F['soil_m_hi'] = int(round(F['soil_days_hi'] / F['air_days']))            # 7
n = lambda v: f"{v:,.0f}"


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.35, text, size=14, color=K.NAVY, bold=True)


def note(sl, text):
    K.tb(sl, 0.4, 6.68, 12.5, 0.4, text, size=10, color=K.GREY)


# ---------------- 1 cover ----------------
def slide_01(prs, F):
    K.cover(prs,
            f"The water cycle: water is moved, not used up, but only {F['fresh']}% of it is fresh and its arrival is shifting",
            "A plain-language explainer on how water reaches us and why supply can run short",
            footer="December 2026")


# ---------------- 2 executive summary ----------------
def slide_02(prs, F):
    sl = K.frame(prs, f"Fresh water is only {F['fresh']}% of Earth's water and its big pools refill slowly, while warming and land use shift where it arrives",
                 "Source: USGS Water Science School; NOAA NWRFC; NASA Science, 5 Dec 2018; IPCC SROCC ch.2; arithmetic on slide 4 note", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['fresh']}%", "of Earth's water is fresh", "USGS"),
        (f"{F['ocean']}%", "is salty ocean", "USGS: over 96%"),
        (f"{n(F['mult'])}x", "slower in groundwater than in air", "10,000+ years vs 9 days"),
        (f"{F['agri']}%", "of withdrawals go to farming", "Global, annual"),
    ], h=1.15)
    pts = [
        ("1  Usable water is a thin slice",
         f"Over 96% of water is ocean and {F['fresh']}% is fresh. Air turns over in about {F['air_days']} days; groundwater can hold water over {n(F['gw_years'])} years."),
        ("2  A sun-driven loop moves water, it does not use it up",
         "Six stages, including soaking into the ground and release by plants, carry water round. Shortage means wrong place, form or season."),
        ("3  Warming shifts where and when water arrives",
         "Water-cycle intensity rose over most of the U.S. between 1945-1974 and 1985-2014; Tibetan Plateau lakes grew with glacier melt."),
        ("4  People already redirect the loop",
         f"Paving cuts infiltration, clearing alters the cycle, and irrigation, a leading cause of groundwater depletion, serves the {F['agri']}% farm share."),
    ]
    for i, (h, d) in enumerate(pts):
        x = 0.4 + (i % 2) * 6.4
        y = 2.9 + (i // 2) * 1.5
        K.rect(sl, x, y, 6.1, 1.2, K.LG)
        K.tb(sl, x + 0.15, y + 0.05, 5.8, 1.1, [[(h, True, K.NAVY)], d], size=14, anchor=MSO_ANCHOR.MIDDLE)
    K.sowhat(sl, "So what: water is not running out, it is moving and sitting in slow stores; the worry is access and renewal, and groundwater and farming decide it.")


# ---------------- 3 jug ----------------
def slide_03(prs, F):
    sl = K.frame(prs, f"Over 96% of Earth's water is ocean and only {F['fresh']}% is fresh; in NOAA's jug, lakes are half an ounce",
                 "Source: NOAA NWRFC, Water Cycle; USGS, Where is Earth's Water?; USGS Water Science School", 3, TOTAL)
    sub(sl, 0.4, 1.45, 7.0, f"Water in NOAA's jug, fluid ounces (oz); oceans at {n(F['oz_ocean'])} oz are off the scale")
    K.chart(sl, 0.4, 1.85, 7.0, 4.15,
            ["Ice and glaciers", "Groundwater", "Atmosphere", "Freshwater lakes"],
            [("oz", [F['oz_ice'], F['oz_gw'], F['oz_air'], F['oz_lake']])],
            colors=[K.NAVY], fmt='0.0', legend=False,
            point_colors=[K.NAVY, K.NAVY, K.NAVY, K.ACC])
    K.bullets(sl, 7.7, 1.45, 5.2, 4.55, [
        f"Oceans fill the jug: 53 gal, 1 qt, 1 pt and 12 oz, or {n(F['oz_ocean'])} oz, and {F['fresh']}% of all water is fresh",
        f"Ice and groundwater hold {F['oz_ice_gw']:.0f} oz together, about {F['lake_mult']} times the lakes' {F['oz_lake']} oz",
        f"Of fresh water, over {F['ice_share']}% is ice and {F['gw_share']}% is ground: about {F['ice_gw_pct']}%, so under 2% is left for everything else",
        f"Rivers and lakes are about {F['rivers_lakes_frac']} of all water: the pool rain refills fastest is the smallest",
    ], size=14, head="What the thin slice means")
    K.sowhat(sl, "So what: a water planet and a scarce supply are both true; the worry is access and renewal, not the planet's total.")
    note(sl, f"Note: oz = 128 per gallon, 32 per quart, 16 per pint. Oceans 53x128+32+16+12 = {n(F['oz_ocean'])}; ice 128+12 = 140; groundwater 32+11.4 = 43.4; "
             f"ice plus groundwater 183.4 / 0.5 = 367, shown as about 370.")


# ---------------- 4 residence time ----------------
def slide_04(prs, F):
    sl = K.frame(prs, f"Water in the air turns over in about {F['air_days']} days; groundwater can hold it over {n(F['gw_years'])} years, about {n(F['mult'])} times longer",
                 "Source: Safekipedia, Water cycle; NOAA NWRFC, Water Cycle; Open WIKI, Residence time", 4, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['air_days']} days", "average time water stays in the air", f"NOAA gives {F['air_days_noaa']} days"),
        (f"{n(F['gw_years'])}+ years", "time water can stay in deep ground", "Groundwater"),
        (f"about {n(F['mult'])}x", "longer underground than in the air", "3.65 million days / 9 days"),
    ], h=1.15)
    rows = [
        ["Pool", "Time water stays in the pool", "Times the air's 9 days"],
        ["Rivers", "A few days", "Same order as air"],
        ["Atmosphere", f"About {F['air_days']} days (NOAA: {F['air_days_noaa']})", "1x (baseline)"],
        ["Soil moisture", "1 to 2 months", f"{F['soil_m_lo']}x to {F['soil_m_hi']}x"],
        ["Lakes", f"{F['lake_years_lo']} to {F['lake_years_hi']} years, by source", f"About {n(F['lake_m_lo'])}x to {n(F['lake_m_hi'])}x"],
        ["Deep groundwater", f"Over {n(F['gw_years'])} years", f"About {n(F['mult'])}x"],
        ["Ice sheets", "Hundreds of thousands of years", "Longer still"],
    ]
    K.table(sl, 0.4, 2.9, 8.0, [2.0, 3.5, 2.5], rows, rowh=0.4, size=14, hl={2, 5}, align_right_from=99)
    K.bullets(sl, 8.7, 2.9, 4.2, 3.1, [
        "Fast pools refill with the next rain; a drawn-down aquifer outlasts any human timescale",
        "Drawing a slow pool faster than it refills is mining, like spending savings, not income",
        f"On NOAA's {F['air_days_noaa']} days the gap is still about {n(F['mult16'])} times",
    ], size=14, head="What the speeds mean")
    K.sowhat(sl, "So what: the same pool matters differently by refill speed; groundwater, the slowest large store, is the one to protect.")
    note(sl, f"Note: multiples = days in pool / 9 days; 10,000 years x 365 = {F['gw_days']/1e6:.2f} million days; {F['gw_days']/1e6:.2f} million / 9 = {n(F['mult_exact'])}, "
             f"shown as about {n(F['mult'])}; / 16 days = about {n(F['mult16'])}. Lakes 17 years from NOAA, 50 to 100 years from Safekipedia.")


# ---------------- 5 cycle ----------------
def slide_05(prs, F):
    sl = K.frame(prs, "The sun drives a loop in which rain that soaks in is drawn up by plants and returned to the air",
                 "Source: NOAA, The Hydrologic Cycle; APEC Water, The Water Cycle Explained, 3 Feb 2024", 5, TOTAL)
    sub(sl, 0.4, 1.45, 7.4, "Six stages of the water cycle, joined in a loop with no start")
    stages = [
        ("Evaporation", "Sun lifts water from oceans, lakes, soil"),
        ("Condensation", "Vapour cools into cloud droplets"),
        ("Precipitation", "Droplets grow too heavy and fall"),
        ("Runoff", "Water not absorbed flows to rivers and sea"),
        ("Infiltration", "Water soaks into soil and groundwater"),
        ("Transpiration", "Plants draw it up and release vapour"),
    ]
    box = (0.4, 1.85, 7.4, 4.15)
    if K.library(sl, 'cycle', stages, box=box) is None:
        K.cycle(sl, *box, stages, center='Sun-driven loop')
    K.bullets(sl, 8.0, 1.45, 4.9, 4.55, [
        "Solar energy powers all six stages; no stage is the start, so water is carried round, not used up",
        "Rain falls when droplets, through collision and coalescence, grow too heavy for rising air to hold",
        "Part of the rain soaks into soil and groundwater, is drawn up by plants and transpired: land recycles water too",
        f"Precipitation averages about {F['precip_mm']} mm ({F['precip_in']} in) a year across oceans and land together",
    ], size=14, head="What the loop shows")
    K.sowhat(sl, "So what: every stage feeds the next, so shortage means water in the wrong place, form or season, not water that has vanished.")


# ---------------- 6 warming ----------------
def slide_06(prs, F):
    sl = K.frame(prs, "Warming shifts where and when water arrives: more rain across most of the U.S., bigger lakes on the Tibetan Plateau",
                 "Source: NASA Science, 5 Dec 2018; IPCC SROCC ch.2, 2019; IPCC AR6; USGS, Where is Earth's Water?", 6, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"+{F['warm']} °C", "global surface warming, 2011-2020 vs 1850-1900", f"Range {F['warm_lo']} to {F['warm_hi']} °C"),
        (f"{F['ice_share']}%+", "of fresh water is locked in ice and glaciers", "Melt draws on a store"),
        ("2 cases", "one U.S.-wide, one local to Tibet", "Neither means more water for all"),
    ], h=1.15)
    rows = [
        ["Scope", "What changed", "Linked cause", "Effect on supply"],
        ["United States, most of the country (U.S. finding only)",
         "Water-cycle intensity rose between 1945-1974 and 1985-2014, mainly from more precipitation",
         "Faster ocean evaporation, land evapotranspiration and precipitation changed river discharge over seven decades",
         "River flows and rain timing shift from past patterns"],
        ["Tibetan Plateau (local finding)",
         "Lakes grew in size and covered pasture; pastoralists changed their seasonal movement",
         "Increased glacier meltwater; the facts do not show what follows once the ice is gone",
         "Near-term swelling of lakes, drawn from an ice store"],
    ]
    K.table(sl, 0.4, 2.9, 12.5, [2.4, 3.6, 3.7, 2.8], rows, rowh=0.95, size=14, hl={1, 2}, align_right_from=99)
    K.sowhat(sl, "So what: more rain is not relief; when and where water arrives is changing, so plan on new patterns, not past ones.")


# ---------------- 7 land use ----------------
def slide_07(prs, F):
    sl = K.frame(prs, "People already redirect the loop: paving cuts infiltration, irrigation drains groundwater and land clearing alters the cycle",
                 "Source: APEC Water, 3 Feb 2024; Wikipedia, Groundwater depletion and Water cycle; NOAA, Hydrologic Cycle; Wikipedia, Water issues in developing countries", 7, TOTAL)
    sub(sl, 0.4, 1.45, 7.6, "Three land-use changes and the stage of the loop each hits")
    rows = [
        ["Change", "Effect on the loop", "Stage hit"],
        ["Urbanization: paving", "Asphalt and concrete cut the water that soaks in and raise runoff", "Infiltration down, runoff up"],
        ["Irrigation", f"A leading human cause of groundwater depletion; groundwater can hold water over {n(F['gw_years'])} years", "Groundwater, slow to refill"],
        ["Clearing and pumping", "Deforestation and groundwater extraction alter natural landscapes and the cycle", "Plants and groundwater, both stages"],
    ]
    K.table(sl, 0.4, 1.85, 7.8, [1.9, 3.7, 2.2], rows, rowh=1.0, size=14, hl={2}, align_right_from=99)
    sub(sl, 8.5, 1.45, 4.4, "Share of global annual water withdrawals, %")
    K.chart(sl, 8.5, 1.85, 4.4, 4.0, ["Agriculture", "Industry", "Households"],
            [("%", [F['agri'], F['ind'], F['house']])], colors=[K.MG], fmt='0', legend=False,
            point_colors=[K.ACC, K.MG, K.MG])
    K.sowhat(sl, f"So what: farming takes {F['agri']}% of withdrawals and irrigation draws the slowest store; protect groundwater and design land to let water soak in.")


slide_01(prs, F); slide_02(prs, F); slide_03(prs, F); slide_04(prs, F)
slide_05(prs, F); slide_06(prs, F); slide_07(prs, F)

print(K.lint(prs))
prs.save(os.environ['DECK_OUT'])