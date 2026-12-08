import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri') if False else None

F = dict(
    acc_pct=0.014, acc_km3=14000, fresh_pct=3, ice_pct=69, gw_pct=30, other_pct=1,
    evap_total=505000, evap_ocean=434000, ocean_pct=86, nproc=8,
    vapor=7, kwh=70, litres=100,
    gl_a=231, gl_b=314, gl_rise=36, gl_2023=548, regions=14, regions_all=19,
    withdrawn=3918, agri_km3=2722, agri_pct=69, four_bn=4,
    atm_days=9, ocean_yrs=3200, ice_yrs="hundreds of thousands of years",
)
F['evap_land'] = F['evap_total'] - F['evap_ocean']
n_ = lambda v: f"{v:,}"
TOTAL = 7


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.35, [text], size=14, color=K.NAVY, bold=True)


def slide_01(prs, F):
    K.cover(prs, f"The water cycle never stops, but only {F['acc_pct']}% of Earth's water is fresh and within easy reach",
            "December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, f"Water is never used up, yet only {F['acc_pct']}% is reachable, warming adds {F['vapor']}% more vapor per 1 °C, and diagrams omit people",
                 "Source: USGS Water Science School; Wikipedia Water scarcity; IPCC AR6 via Wikipedia Water vapor; NASA GPM; Nature 2025 glacier study", 2, TOTAL)
    rows = [["Question", "Answer", "Key number"],
            ["How much water can we reach?", f"Freshwater is {F['fresh_pct']}% of all water; the reachable part is {n_(F['acc_km3'])} km3", f"{F['acc_pct']}%"],
            ["How does water move?", f"{F['nproc']} processes; the ocean supplies most evaporation. Air holds a molecule about {F['atm_days']} days, the ocean {n_(F['ocean_yrs'])} years", f"{F['ocean_pct']}% ocean"],
            ["What does warming change?", "More vapor gives heavier storms; drying over some land is a separate effect", f"{F['vapor']}% per 1 °C"],
            ["What do diagrams miss?", f"Glacier loss rose from {F['gl_a']} to {F['gl_b']} Gt a year; farming takes most withdrawals", f"{F['agri_pct']}% farming"]]
    K.table(sl, 0.4, 1.45, 12.5, [3.3, 6.7, 2.5], rows, rowh=0.62, size=14, align_right_from=2)
    K.kpi_cards(sl, 0.4, 4.85, 12.5, [(f"{F['acc_pct']}%", "Fresh and easily accessible", "of all water"),
                                      (f"{F['ocean_pct']}%", "Of evaporation is over the ocean", "global"),
                                      (f"{F['vapor']}%", "More vapor per 1 °C", "medium confidence"),
                                      (f"+{F['gl_rise']}%", "Glacier loss rate, 2000-11 to 2012-23", "Gt a year")], h=1.15)
    K.sowhat(sl, "So what: the cycle keeps running; the problem is how little water is reachable and how warming reshapes where it falls.")


def slide_03(prs, F):
    sl = K.frame(prs, f"Scarcity is about storage: of all water, only {n_(F['acc_km3'])} km3, or {F['acc_pct']}%, is fresh and easily accessible",
                 "Source: Wikipedia Water; Wikipedia Water scarcity; WMO Water (2022). Another source puts freshwater at 2.5-2.75% of all water", 3, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [("100%", "All water on Earth", "about 97% is saline"),
                                      (f"{F['fresh_pct']}%", "Freshwater", "share of all water"),
                                      (f"{F['acc_pct']}%", "Fresh and easily accessible", f"{n_(F['acc_km3'])} km3")], h=1.15)
    sub(sl, 0.4, 2.9, 6.4, "Where freshwater is stored, % of all freshwater")
    K.chart(sl, 0.4, 3.25, 6.4, 2.75, ["Glaciers and snow", "Groundwater", "Lakes, rivers, air, life"],
            [("Share", [F['ice_pct'], F['gw_pct'], F['other_pct']])], fmt='0"%"',
            point_colors=[K.MG, K.NAVY, K.ACC], horizontal=True)
    K.bullets(sl, 7.1, 2.9, 5.8, 3.1, [
        f"Slightly over two thirds of freshwater is frozen ({F['ice_pct']}%), so the largest store cannot be drawn on",
        f"Groundwater holds {F['gw_pct']}%; only {F['other_pct']}% sits in lakes, rivers, air and living things",
        "Little is reachable, so scarcity is felt even while the cycle keeps renewing",
        "The 2.5-2.75% range in another source does not change the picture"], size=14, head="What it means")
    K.sowhat(sl, "So what: people feel scarcity because little water is reachable, not because the cycle is running out.")


def slide_04(prs, F):
    sl = K.frame(prs, f"Water moves at very different speeds: about {F['atm_days']} days in the air, {n_(F['ocean_yrs'])} years in the ocean",
                 "Source: Wikipedia Residence time; Wikipedia Marine biogeochemical cycles; Wikipedia Water cycle. Residence time is the average time a molecule stays in a reservoir", 4, TOTAL)
    sub(sl, 0.4, 1.45, 7.6, "Average residence time by reservoir, as reported (ranges, not points)")
    rows = [["Reservoir", "Residence time"],
            ["Rivers", "A few days"],
            ["Atmosphere", f"About {F['atm_days']} days"],
            ["Small glaciers", "A few decades"],
            ["Ocean", f"About {n_(F['ocean_yrs'])} years"],
            ["Deep aquifers", "Up to millions of years"],
            ["Continental ice sheets", "Hundreds of thousands of years"]]
    K.table(sl, 0.4, 1.85, 7.6, [3.2, 4.4], rows, rowh=0.58, size=14, hl={2, 4, 6})
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Fast stores (air, rivers) turn over in days, so rain can refill them quickly",
        "Slow stores (ice sheets, deep aquifers) turn over over very long times, so water in them is effectively out of play",
        "Antarctic ice or deep groundwater can hold water for ten thousand years",
        "The same molecule can spend days in the air or millennia in ice"], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: renewal is fast only where water is already in play; the slow stores cannot be counted on within a lifetime.")


def slide_05(prs, F):
    sl = K.frame(prs, f"{F['nproc']} processes move water, and the ocean supplies {F['ocean_pct']}% of global evaporation",
                 f"Source: Wikipedia Water cycle. Land evaporation = {n_(F['evap_total'])} - {n_(F['evap_ocean'])} = {n_(F['evap_land'])} km3 (our arithmetic)", 5, TOTAL)
    sub(sl, 0.4, 1.45, 5.6, "Annual evapotranspiration, km3 a year")
    K.chart(sl, 0.4, 1.85, 5.6, 4.15, ["Ocean", "Land"], [("km3", [F['evap_ocean'], F['evap_land']])],
            fmt='#,##0', point_colors=[K.ACC, K.MG])
    rows = [["Processes 1-4", "Processes 5-8"],
            ["Evaporation", "Sublimation"], ["Transpiration", "Infiltration"],
            ["Condensation", "Surface runoff"], ["Precipitation", "Subsurface flow"]]
    K.table(sl, 6.3, 1.45, 6.6, [3.3, 3.3], rows, rowh=0.4, size=14)
    K.bullets(sl, 6.3, 3.6, 6.6, 2.4, [
        f"The ocean gives {n_(F['evap_ocean'])} of {n_(F['evap_total'])} km3 evaporated each year",
        "Infiltration moves water from the surface into the ground as soil moisture or groundwater",
        f"Evaporating {F['litres']} L takes about {F['kwh']} kWh of solar energy, released again on condensation"], size=14)
    K.sowhat(sl, "So what: the ocean is the engine room; the sun lifts the water and condensation hands the energy back to the air.")


def slide_06(prs, F):
    sl = K.frame(prs, f"Each 1 °C of warming adds about {F['vapor']}% more vapor, which brings heavier storms and, separately, drier land",
                 f"Source: Wikipedia Effects of climate change on the water cycle; IPCC AR6 via Wikipedia Water vapor; NASA GPM; WMO Water (2022). Index compounds {F['vapor']}% per °C (our arithmetic)", 6, TOTAL)
    sub(sl, 0.4, 1.45, 6.2, "Vapor capacity index, 0 °C warming = 100")
    vals = [round(100 * (1 + F['vapor'] / 100) ** i, 1) for i in range(4)]
    K.chart(sl, 0.4, 1.85, 6.2, 4.15, ["0 °C", "+1 °C", "+2 °C", "+3 °C"], [("Index", vals)],
            fmt='0.0', point_colors=[K.MG, K.MG, K.NAVY, K.ACC])
    K.bullets(sl, 6.9, 1.45, 6.0, 2.2, [
        f"Saturation vapor pressure rises {F['vapor']}% per 1 °C; total vapor is expected to follow (medium confidence)",
        "More evaporation means more frequent and intense storms",
        "WMO reports more heavy precipitation and flooding"], size=14, head="Effect 1: heavier storms")
    K.bullets(sl, 6.9, 3.85, 6.0, 2.15, [
        "Increased evaporation also contributes to drying over some land areas",
        "WMO reports dry soils and more intense droughts",
        "The regional pattern is not given in the sources"], size=14, head="Effect 2: drier land, a separate effect")
    K.sowhat(sl, "So what: expect wetter storms and drier soils in different places, not a uniformly wetter or drier world.")


def slide_07(prs, F):
    sl = K.frame(prs, f"Textbook diagrams leave out people, while glacier loss rose {F['gl_rise']}% and farming takes {F['agri_pct']}% of withdrawals",
                 "Source: USGS Water Cycle Diagrams; Abbott et al. 2019; Nature 2025 glacier study; Wikipedia Water footprint (2007 data); Wikipedia Water scarcity", 7, TOTAL)
    K.cycle(sl, 0.4, 1.45, 6.9, 4.5, [
        ("Evaporation", f"{F['ocean_pct']}% from the ocean"),
        ("Rain and snow", "Condensation, precipitation"),
        ("Ice store", f"Loss {F['gl_a']} to {F['gl_b']} Gt a year"),
        ("Rivers, groundwater", "Runoff, infiltration"),
        ("Human use", f"Farming takes {F['agri_pct']}%")], center="Water cycle with people")
    K.bullets(sl, 7.6, 1.45, 5.3, 4.5, [
        "The USGS diagram shows natural conditions only; Abbott et al. (2019) say human domination is absent from depictions",
        f"Glacier loss rose {F['gl_rise']} ± 10% to {F['gl_b']} Gt a year, a record {F['gl_2023']} ± 120 Gt in 2023; {F['regions']} of {F['regions_all']} regions lost more",
        f"Agriculture took {F['agri_pct']}% of the {n_(F['withdrawn'])} km3 withdrawn in 2007",
        f"About {F['four_bn']} billion people face severe scarcity at least one month a year"], size=14, head="What the picture must add")
    K.sowhat(sl, "So what: replace the textbook loop with one that shows human use and a shrinking ice store, and judge water policy by it.")


prs = K.new_prs()
K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])