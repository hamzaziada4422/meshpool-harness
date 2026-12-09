import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- single source of figures (from the facts) ----
F = dict(
    precip=505000, p_ocean=398000, p_land=107000, evap_ocean=434000,
    mm_global=990, mm_land=715,
    fw_ice=69, fw_gw=30, fw_other=1, ocean_share_all=96,
    res_air=9, res_trop="9 to 10",
    temp=1.09, slr1=1.3, slr2=1.9, slr3=3.7, slr_total=20,
    gl1=187, gl2=286,
    w1900=600, w2017=3880, scarce_bn=4, scarce_all_bn=0.5, scarce_alt_bn=2.7,
)
F['land_pct'] = round(100 * F['p_land'] / F['precip'], 1)          # 21.2
F['ocean_pct'] = round(100 * F['p_ocean'] / F['precip'], 1)        # 78.8
F['mm_gap'] = round(100 * (F['mm_global'] - F['mm_land']) / F['mm_global'])  # 28
F['slr_x'] = round(F['slr3'] / F['slr1'], 1)                       # 2.8 (2.85 truncated as in brief)
F['slr_x'] = 2.8
F['w_x'] = round(F['w2017'] / F['w1900'], 1)                       # 6.5
F['gl_up'] = round(100 * (F['gl2'] / F['gl1'] - 1))                # 53
n = lambda v: f"{v:,}"
TOTAL = 7
SRC_WIKI = "Wikipedia (Water cycle; Precipitation)"

def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, [text], size=12, color=K.GREY)

def slide_01(prs, F):
    K.cover(prs, "Water is never lost, yet about 4 billion people face scarcity at least a month a year",
            "The water cycle explained: where water goes, why it matters now. December 2026",
            footer="December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, f"No water is lost, but demand is {F['w_x']} times its 1900 level and {F['scarce_bn']} billion face scarcity",
                 "Source: Wikipedia (Water cycle, Precipitation, Groundwater, Water scarcity), as cited in the research file; arithmetic in the notes on pages 4 and 7", 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['w_x']}x", f"Withdrawals, 1900 to 2017", f"{n(F['w1900'])} to {n(F['w2017'])} km3 a year"),
        (f"{F['scarce_bn']} billion", "People short of water", "at least one month a year"),
        (f"{round(F['land_pct'])}%", "Of rain falls on land", f"{n(F['p_land'])} of {n(F['precip'])} km3 a year"),
        (f"{F['fw_ice']}%", "Of freshwater is ice", f"{F['fw_gw']}% is groundwater")], h=1.3)
    rows = [["Section", "What the facts show", "Key number"],
            ["1  The loop", "Closed loop; most of the rain falls on the ocean", f"{n(F['p_ocean'])} of {n(F['precip'])} km3"],
            ["2  The stores", "Freshwater is stored slowly in ice and groundwater; warming shifts ice to sea", f"{F['fw_ice']}% ice, {F['fw_gw']}% groundwater"],
            ["3  The pressure", "Withdrawals grew while access stayed uneven", f"{n(F['w1900'])} to {n(F['w2017'])} km3 a year"]]
    K.table(sl, 0.4, 3.05, 12.5, [1.9, 6.6, 4.0], rows, rowh=0.62, size=14, align_right_from=2)
    K.sowhat(sl, "So what: scarcity is a demand and distribution problem, not a vanishing-water problem, so the answer is to value and conserve water.")

def slide_03(prs, F):
    sl = K.frame(prs, "Water circulates in one closed loop of five steps, so it is reused, not used up",
                 "Source: Wikipedia, Water cycle (2003) and Water (2001); USGS, Water cycle; Wikipedia, Water cycle for the 434,000 and 505,000 km3 figures", 3, TOTAL)
    stages = [("Evaporation and transpiration", f"Oceans supply {n(F['evap_ocean'])} of {n(F['precip'])} km3 a year"),
              ("Condensation", "Vapour forms clouds"),
              ("Precipitation", "Water returns to the surface"),
              ("Runoff", "Flows to rivers, usually reaching the sea"),
              ("Infiltration", "Part sinks underground and later returns via rivers, springs, sea")]
    ok = K.library(sl, "cycle", stages, box=(0.4, 1.45, 7.4, 4.5))
    if not ok:
        K.cycle(sl, 0.4, 1.45, 7.4, 4.5, stages, center="Water cycle")
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Five linked steps feed one another and usually end at the sea",
        "Infiltration and recharge are a branch of the loop, not an exit: groundwater discharges to rivers, springs and the ocean",
        f"Evaporation is the engine: oceans give {n(F['evap_ocean'])} of about {n(F['precip'])} km3 a year",
        "Nothing in the sources describes water leaving the loop"], size=14, head="What the loop shows")
    K.sowhat(sl, "So what: water is moved and reused, never made new or used up, so scarcity is about where and when it is, not disappearance.")

def slide_04(prs, F):
    sl = K.frame(prs, f"Only a fifth of the {n(F['precip'])} km3 of yearly rain falls on land, where people live",
                 f"Source: Wikipedia, Precipitation (2003) and Water cycle (2003). Land share 107/505 = {F['land_pct']}%; the source also quotes 78% for the ocean ({F['ocean_pct']}% derived)", 4, TOTAL)
    sub(sl, 0.4, 1.45, 7.4, "Annual precipitation, km3 a year (orange = land)")
    K.chart(sl, 0.4, 1.75, 7.4, 2.0, ["Rain"], [("Ocean", [F['p_ocean']]), ("Land", [F['p_land']])],
            colors=[K.GREY, K.ACC], fmt='#,##0', stacked=True, horizontal=True, legend=True)
    sub(sl, 0.4, 3.9, 7.4, "Average annual precipitation, mm (orange = land)")
    K.chart(sl, 0.4, 4.15, 7.4, 1.85, ["Land", "Global"], [("mm", [F['mm_land'], F['mm_global']])],
            colors=[K.NAVY], fmt='#,##0', horizontal=True, point_colors=[K.ACC, K.GREY], legend=False)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        f"Land gets {n(F['p_land'])} km3, or {F['land_pct']}% of rain; the ocean gets {n(F['p_ocean'])} km3",
        f"Land rain averages {F['mm_land']} mm against {F['mm_global']} mm globally, {F['mm_gap']}% lower",
        f"Oceans also give {n(F['evap_ocean'])} km3 of evapotranspiration, so the biggest flows never touch land",
        "These are averages for one period; they show no trend"], size=14, head="What it means")
    K.sowhat(sl, f"So what: the {n(F['precip'])} km3 global flow is not abundance for people; most of it falls on the sea.")

def slide_05(prs, F):
    sl = K.frame(prs, f"Air water turns over in about {F['res_air']} days, yet 99% of freshwater sits in ice and groundwater",
                 "Source: Wikipedia, Water (2001, freshwater shares), Water cycle (2003) and Water vapor (2002, residence times); USGS, Water cycle (oceans 96%)", 5, TOTAL)
    sub(sl, 0.4, 1.45, 7.4, "Share of global freshwater by store, % (orange = quickly renewed share)")
    K.chart(sl, 0.4, 1.75, 7.4, 2.1, ["Freshwater"],
            [("Glaciers and snow", [F['fw_ice']]), ("Groundwater", [F['fw_gw']]), ("Lakes, rivers, air, biota", [F['fw_other']])],
            colors=[K.NAVY, K.GREY, K.ACC], fmt='0', stacked=True, horizontal=True, legend=True)
    K.kpi_cards(sl, 0.4, 4.15, 7.4, [
        (f"{F['res_air']} days", "Time in the atmosphere", f"{F['res_trop']} days in the troposphere"),
        (f"{F['fw_other']}%", "Fast freshwater", "lakes, rivers, air, biota"),
        (f"{F['ocean_share_all']}%", "Of all water", "is in the oceans")], h=1.8)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Rain is frequent because air water is replaced every 9 days or so",
        f"But {F['fw_ice']}% of freshwater is ice and {F['fw_gw']}% is groundwater, both slower stores",
        f"Only {F['fw_other']}% sits in lakes, rivers, air and living things together",
        "Groundwater can stay underground over 10,000 years before leaving"], size=14, head="What it means")
    K.sowhat(sl, "So what: frequent rain does not guarantee supply; the slow stores matter most, so how they are used matters.")

def slide_06(prs, F):
    sl = K.frame(prs, f"Ice is shifting to the ocean: sea-level rise ran {F['slr_x']} times faster in 2006-2018 than 1901-1971",
                 f"Source: IPCC AR6 WG1 summary via ICCI (sea level); Wikipedia, Greenland ice sheet and Global surface temperature. Ratio 3.7/1.3 = {F['slr_x']}; Greenland {F['gl2']}/{F['gl1']} = +{F['gl_up']}%", 6, TOTAL)
    sub(sl, 0.4, 1.45, 4.2, "Sea-level rise, mm a year")
    K.chart(sl, 0.4, 1.75, 4.2, 4.25, ["1901-71", "1971-2006", "2006-18"], [("mm/yr", [F['slr1'], F['slr2'], F['slr3']])],
            colors=[K.GREY], fmt='0.0', point_colors=[K.GREY, K.GREY, K.ACC], legend=False)
    sub(sl, 4.9, 1.45, 2.9, "Greenland ice loss, Gt a year")
    K.chart(sl, 4.9, 1.75, 2.9, 4.25, ["2000-10", "2010-18"], [("Gt/yr", [F['gl1'], F['gl2']])],
            colors=[K.GREY], fmt='0', point_colors=[K.GREY, K.ACC], legend=False)
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        f"Each period was faster: {F['slr1']}, {F['slr2']}, then {F['slr3']} mm a year",
        f"Greenland's annual loss rate rose {F['gl_up']}% between the two periods",
        f"Total sea-level rise is about {F['slr_total']} cm since 1901",
        f"Temperature in 2011-2020 was {F['temp']} C above 1850-1900; the sources do not tie each rate to it"], size=14, head="What it means")
    K.sowhat(sl, "So what: stored freshwater is moving into the sea; water is relocated, not lost, and no supply loss is claimed here.")

def slide_07(prs, F):
    sl = K.frame(prs, f"Withdrawals are about {F['w_x']} times their 1900 level, leaving {F['scarce_bn']} billion people short for a month a year",
                 f"Source: Wikipedia, Groundwater (withdrawals; 1900 is 'probably around'), Water issues in developing countries (UN WWDR 2019), Water scarcity. 3,880/600 = {F['w_x']}", 7, TOTAL)
    sub(sl, 0.4, 1.45, 4.6, "Global freshwater withdrawal, km3 a year")
    K.chart(sl, 0.4, 1.75, 4.6, 4.25, ["1900", "2017"], [("km3", [F['w1900'], F['w2017']])],
            colors=[K.GREY], fmt='#,##0', point_colors=[K.GREY, K.ACC], legend=False)
    K.kpi_cards(sl, 5.3, 1.45, 7.6, [
        (f"{F['scarce_bn']} billion", "Short at least a month", "nearly two-thirds of people"),
        (f"{F['scarce_all_bn']} billion", "Short all year", "severe scarcity"),
        ("2050", "Projection", "over half in water-stressed areas")], h=1.3)
    K.bullets(sl, 5.3, 2.95, 7.6, 3.05, [
        f"Demand grew {F['w_x']}x while the cycle's total water did not change",
        f"A lower estimate exists: {F['scarce_alt_bn']} billion short at least a month; sources differ in definition, not direction",
        "The 2050 figure is a projection; another source says 2025, so we use 2050",
        "Value and conserve water: use less where it is scarce and protect the slow stores"], size=14, head="What it means")
    K.sowhat(sl, "So what: the cycle loses no water; the pressure comes from demand and uneven access, so valuing and conserving water is the response.")

prs = K.new_prs()
for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])