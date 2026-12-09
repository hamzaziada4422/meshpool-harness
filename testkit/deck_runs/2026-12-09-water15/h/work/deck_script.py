import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

F = dict(
    precip=505000, p_ocean=398000, p_land=107000, evap_ocean=434000,
    mm_global=990, mm_land=715,
    fw_ice=69, fw_gw=30, fw_other=1, ocean_share_all=96,
    res_air=9, res_trop="9 to 10",
    temp=1.09, slr1=1.3, slr2=1.9, slr3=3.7, slr_total=20,
    gl1=187, gl2=286,
    w1900=600, w2017=3880, scarce_bn=4, scarce_all_bn=0.5, scarce_alt_bn=2.7,
)
F['land_pct'] = round(100 * F['p_land'] / F['precip'], 1)
F['ocean_pct'] = round(100 * F['p_ocean'] / F['precip'], 1)
F['mm_gap'] = round(100 * (F['mm_global'] - F['mm_land']) / F['mm_global'])
F['slow'] = F['fw_ice'] + F['fw_gw']
F['w_x'] = round(F['w2017'] / F['w1900'], 1)
F['gl_up'] = round(100 * (F['gl2'] / F['gl1'] - 1))
n = lambda v: f"{v:,}"
TOTAL = 7

def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, [text], size=12, color=K.GREY)

def slide_01(prs, F):
    K.cover(prs, f"Water is never lost, yet about {F['scarce_bn']} billion people face scarcity at least a month a year",
            "The water cycle explained: where water goes and why it matters now. December 2026",
            footer="December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, "Water is not running out; we are drawing it faster than it is available where people live",
                 f"Source: USGS Water Science School, Water cycle; UN World Water Development Report 2019; IPCC AR6 WG1. Withdrawals {n(F['w2017'])}/{n(F['w1900'])} = {F['w_x']}; land rain {n(F['p_land'])}/{n(F['precip'])} = {F['land_pct']}%", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['w_x']}x", "Withdrawals, 1900 to 2017", f"{n(F['w1900'])} to {n(F['w2017'])} km3 a year"),
        (f"{F['scarce_bn']} billion", "People short of water", "at least one month a year"),
        (f"{round(F['land_pct'])}%", "Of rain falls on land", f"{n(F['p_land'])} of {n(F['precip'])} km3 a year"),
        (f"{F['slow']}%", "Of freshwater is ice or groundwater", f"{F['fw_ice']}% ice, {F['fw_gw']}% groundwater")], h=1.3)
    rows = [["Argument", "What it means for the reader"],
            ["1  One closed loop", "Water is moved and reused, so scarcity is not water disappearing"],
            ["2  Rain falls mostly on the sea", "The global flow is not abundance for people; most of it never reaches land"],
            ["3  Supply sits in slow stores", "Frequent rain does not guarantee supply; ice is moving to the sea, not out of the loop"],
            ["4  Withdrawals keep rising", "Pressure comes from how much we draw and where, so use and protect water with care"]]
    K.table(sl, 0.4, 3.05, 12.5, [3.6, 8.9], rows, rowh=0.57, size=14)
    K.sowhat(sl, "So what: the problem is demand and uneven access, not vanishing water, so the response is to value and conserve it.")

def slide_03(prs, F):
    sl = K.frame(prs, "Water circulates in one closed loop that ends at the sea, so it is reused, not used up",
                 "Source: USGS Water Science School, Water cycle; NASA, Exploring the Water Cycle. Fluxes: 434,000 and 505,000 km3 a year as compiled in the research file", 3, TOTAL)
    stages = [("Ocean", f"Holds {F['ocean_share_all']}% of all water"),
              ("Evaporation and transpiration", f"Oceans give {n(F['evap_ocean'])} of {n(F['precip'])} km3 a year"),
              ("Condensation", "Vapour forms clouds"),
              ("Precipitation", f"{n(F['precip'])} km3 a year, {n(F['p_ocean'])} on the ocean"),
              ("Runoff", "Rivers carry water back to the sea")]
    box = (0.4, 1.45, 7.4, 3.6)
    if not K.library(sl, "cycle", stages, box=box):
        K.cycle(sl, *box, stages, center="")
    K.tb(sl, 0.4, 5.35, 7.4, 0.65,
         [[("Branch, not exit: ", True, K.ACC), ("infiltration sends water underground; it returns to rivers, springs and the ocean", False, K.NAVY)]],
         size=14, fill=K.LG, anchor='middle')
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Five steps feed one another: ocean, evaporation and transpiration, condensation, precipitation, runoff",
        "Infiltration and recharge are a side branch: groundwater discharges to rivers, springs and the ocean",
        f"Evaporation is the engine: oceans give {n(F['evap_ocean'])} of about {n(F['precip'])} km3 a year",
        "None of the sources describes water leaving the loop"], size=14, head="What the loop shows")
    K.sowhat(sl, "So what: water is moved and reused, never made new or used up, so scarcity is about where and when it is.")

def slide_04(prs, F):
    sl = K.frame(prs, f"Only a fifth of the {n(F['precip'])} km3 of yearly rain falls on land, where people live",
                 f"Source: USGS Water Science School; NASA water cycle data as compiled in the research file. Land share {n(F['p_land'])}/{n(F['precip'])} = {F['land_pct']}%; the source quotes 78% ocean ({F['ocean_pct']}% derived, rounding)", 4, TOTAL)
    sub(sl, 0.4, 1.45, 7.4, "Annual precipitation, km3 a year (orange = land)")
    K.chart(sl, 0.4, 1.75, 7.4, 2.0, ["Rain"], [("Ocean", [F['p_ocean']]), ("Land", [F['p_land']])],
            colors=[K.GREY, K.ACC], fmt='#,##0', stacked=True, horizontal=True, legend=True)
    sub(sl, 0.4, 3.9, 7.4, "Average annual precipitation, mm (orange = land)")
    K.chart(sl, 0.4, 4.15, 7.4, 1.85, ["Land", "Global"], [("mm", [F['mm_land'], F['mm_global']])],
            colors=[K.NAVY], fmt='#,##0', horizontal=True, point_colors=[K.ACC, K.GREY], legend=False)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        f"Land gets {n(F['p_land'])} km3, {F['land_pct']}% of rain; the ocean gets {n(F['p_ocean'])} km3",
        f"Land rain averages {F['mm_land']} mm against {F['mm_global']} mm globally, {F['mm_gap']}% lower",
        f"Oceans also give {n(F['evap_ocean'])} km3 of evapotranspiration, so the largest flows never touch land",
        "These are averages for one period and show no trend"], size=14, head="What it means")
    K.sowhat(sl, f"So what: the {n(F['precip'])} km3 global flow is not abundance for people; most of it falls on the sea.")

def slide_05(prs, F):
    sl = K.frame(prs, f"Frequent rain is no guarantee of supply: {F['slow']}% of freshwater sits in slow stores",
                 "Source: UN and USGS freshwater shares as compiled in the research file; USGS Water Science School (oceans 96%); residence times from the research file's water cycle sources", 5, TOTAL)
    sub(sl, 0.4, 1.45, 7.4, "Share of global freshwater by store, % (lakes, rivers, air and biota hold the remaining 1%)")
    K.chart(sl, 0.4, 1.75, 7.4, 2.2, ["Glaciers and snow", "Groundwater"], [("%", [F['fw_ice'], F['fw_gw']])],
            colors=[K.NAVY], fmt='0"%"', horizontal=True, point_colors=[K.NAVY, K.GREY], legend=False)
    K.kpi_cards(sl, 0.4, 4.25, 7.4, [
        (f"{F['fw_other']}%", "Of freshwater", "lakes, rivers, air, biota"),
        (f"{F['res_air']} days", "Time in the air", f"{F['res_trop']} days in troposphere"),
        (f"{F['ocean_share_all']}%", "Of all water (not freshwater)", "is in the oceans")], h=1.7)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        f"Air water is replaced about every {F['res_air']} days, so rain is frequent",
        "Rivers turn over in a few days; large lakes take up to several decades",
        "Groundwater residence runs from days to millennia; continental ice sheets take hundreds of thousands of years",
        f"The {F['fw_other']}% in lakes, rivers, air and biota is the only freshwater share named as short-term storage"], size=14, head="What it means")
    K.sowhat(sl, "So what: rain falls often, but the stored water is slow to refill, so how groundwater and ice are used matters.")

def slide_06(prs, F):
    sl = K.frame(prs, f"Melting ice is moving stored water into the sea, and faster: sea level rose {F['slr3']} mm a year in 2006-2018 vs {F['slr1']} in 1901-1971",
                 f"Source: IPCC AR6 WG1 Summary for Policymakers (sea level, 2021); Greenland ice sheet mass balance as compiled in the research file. Greenland {F['gl2']}/{F['gl1']} = +{F['gl_up']}%; rates are per year", 6, TOTAL)
    sub(sl, 0.4, 1.45, 4.2, "Global sea-level rise, mm a year")
    K.chart(sl, 0.4, 1.75, 4.2, 4.25, ["1901-71", "1971-2006", "2006-18"], [("mm/yr", [F['slr1'], F['slr2'], F['slr3']])],
            colors=[K.GREY], fmt='0.0', point_colors=[K.GREY, K.GREY, K.ACC], legend=False)
    sub(sl, 4.9, 1.45, 2.9, "Greenland ice loss, Gt a year")
    K.chart(sl, 4.9, 1.75, 2.9, 4.25, ["2000-10", "2010-18"], [("Gt/yr", [F['gl1'], F['gl2']])],
            colors=[K.GREY], fmt='0', point_colors=[K.GREY, K.ACC], legend=False)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        f"Each period was faster, and rates are per year, so the 70-year and 12-year periods compare fairly",
        f"Greenland's loss rate rose {F['gl_up']}% between 2000-2010 and 2010-2018",
        f"Total sea-level rise is about {F['slr_total']} cm since 1901",
        f"Temperature in 2011-2020 was {F['temp']} C above 1850-1900; the sources do not tie each rate to it",
        "This relocates water; it does not cut the supply people draw on"], size=14, head="What it means")
    K.sowhat(sl, "So what: warming relocates stored freshwater to the ocean; the water stays in the loop and no supply loss is claimed.")

def slide_07(prs, F):
    sl = K.frame(prs, "Scarcity is a demand and distribution problem, so value and conserve water: withdrawals are 6.5 times 1900",
                 f"Source: UN World Water Development Report 2019 (4 billion, half a billion); global withdrawal series in the research file; MIT water-stress projection. {n(F['w2017'])}/{n(F['w1900'])} = {F['w_x']}", 7, TOTAL)
    sub(sl, 0.4, 1.45, 3.8, "Global freshwater withdrawals, km3 a year")
    K.chart(sl, 0.4, 1.75, 3.8, 4.25, ["1900", "2017"], [("km3", [F['w1900'], F['w2017']])],
            colors=[K.GREY], fmt='#,##0', point_colors=[K.GREY, K.ACC], legend=False)
    K.kpi_cards(sl, 4.5, 1.45, 8.4, [
        (f"{F['scarce_bn']} billion", "Short a month a year", "nearly two-thirds of people"),
        (f"{F['scarce_all_bn']} billion", "Short all year", "severe scarcity"),
        ("2050", "Projection, not measured", "over half in water-stressed areas")], h=1.15)
    rows = [["What to do", "Measure from this deck"],
            ["Use less where water is short", f"Withdrawals {n(F['w2017'])} km3 a year in 2017, {F['w_x']}x 1900"],
            ["Protect the slow stores", f"Ice holds {F['fw_ice']}% and groundwater {F['fw_gw']}% of freshwater"],
            ["Plan for 2050", f"Projected: over half of people water-stressed"]]
    K.table(sl, 4.5, 2.9, 8.4, [3.2, 5.2], rows, rowh=0.55, size=14)
    K.tb(sl, 4.5, 5.2, 8.4, 0.8,
         [f"Sources differ: another estimate gives {F['scarce_alt_bn']} billion short at least a month, and one source dates the half-world figure to 2025. We use {F['scarce_bn']} billion and 2050. Owners and dates are not set in the sources."],
         size=13, color=K.GREY)
    K.sowhat(sl, "So what: the loop loses no water, so the action is to cut withdrawals and protect slow stores; track withdrawals against 3,880 km3 a year.")

prs = K.new_prs()
for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])