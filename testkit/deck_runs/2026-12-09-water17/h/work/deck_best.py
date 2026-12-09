import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

# Figures dict: every number on every slide is formatted from here
F = dict(ocean=96.5, fresh=2.5, saline=0.9, ice=68.7, gw=30.1, surf=1.2,
         usgs_ocean=97.2, ppl=4, temp=1.55, tol=0.13)
F['surf_total'] = round(F['fresh'] * F['surf'] / 100, 2)    # 0.03% of all water (derived)
F['gw_total'] = round(F['fresh'] * F['gw'] / 100, 2)        # 0.75% of all water (derived)
F['ice_total'] = round(F['fresh'] * F['ice'] / 100, 2)      # 1.72% of all water (derived)
F['rl'] = round(1 / 150, 4)                                 # 1/150th of 1% = 0.0067% (USGS)
F['gw_x'] = round(F['gw_total'] / F['surf_total'])          # about 25x
TOTAL = 7
S = f"{F['surf_total']}%"           # the one headline slice: surface and other freshwater
RL = f"{F['rl']}%"                  # labelled subset: rivers and lakes

def cyc(sl, items, box, center):
    if K.library(sl, 'cycle', items, box=box) is None:
        K.cycle(sl, *box, items, center=center)

def slide_01(prs, F):
    K.cover(prs, f"Water is never lost, but surface and other freshwater is only {S} of all water",
            "How the water cycle works, why usable water is scarce and what is changing it | December 2026",
            footer="Explainer for a general audience")

def slide_02(prs, F):
    sl = K.frame(prs, f"No water is lost, but only {S} of it is surface and other freshwater, so where and when it arrives decides who has enough",
                 "Source: NOAA, The water cycle; USGS, Where is Earth's Water?; WMO, State of the Global Climate 2024; IPCC AR6 WG1 ch. 8 (Hoekstra 2016). 0.03% = 2.5% x 1.2%", 2, TOTAL)
    rows = [("3 loops", K.NAVY, "Water moves in three linked loops", "Air, land surface and underground feed each other, so one drop of rain can end up in several stores."),
            (S, K.ACC, "Surface and other freshwater is the slice of all water",
             f"Oceans hold {F['ocean']}% and freshwater {F['fresh']}%; rivers and lakes are a subset of the slice, about 1/150th of 1% ({RL})."),
            ("More, but fewer", K.NAVY, "Warming makes rain less usable, not just wetter",
             "Rain rises on average but arrives in fewer, heavier falls with longer dry gaps."),
            (f"{F['ppl']} billion", K.NAVY, "People act on every loop",
             "We redirect, dam, drain, use and pollute water on land; about 4 billion face severe scarcity (Hoekstra 2016).")]
    y = 1.45
    for big, col, head, det in rows:
        K.tb(sl, 0.4, y, 3.4, 0.9, big, size=26, bold=True, color=col, anchor='middle', fill=K.LG)
        K.tb(sl, 4.1, y, 8.8, 0.9, [[(head, True, K.NAVY)], det], size=14, anchor='middle', fill=K.LG)
        y += 1.2
    K.sowhat(sl, "So what: the loop conserves water, but the slice on the land is thin, so timing and use matter more than total volume.")

def slide_03(prs, F):
    sl = K.frame(prs, "Rain is only one step of three linked loops, so warming and human use can act on any of them",
                 "Source: USGS, The Water Cycle (PNG); NOAA, The water cycle", 3, TOTAL)
    cyc(sl, [("Air and surface", "Evaporation, evapotranspiration, precipitation"),
             ("Land surface", "Snowmelt, runoff, streamflow"),
             ("Underground", "Infiltration, recharge, springs, discharge to rivers and oceans")],
        (0.4, 1.45, 7.4, 4.5), "Water cycle")
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Warming enters the air loop: warmer air evaporates more and holds more vapor before it condenses (NOAA)",
        "Dams, redirected rivers and drained wetlands change the land loop (USGS)",
        "Fertilizer and pesticides wash through infiltration into groundwater, so surface pollution reaches the underground loop (USGS)",
        "The textbook circle of evaporation, condensation and precipitation is a useful model, but the real cycle is more complicated (NOAA)"],
        size=14, head="Where change enters each loop")
    K.sowhat(sl, "So what: any later change in climate or use lands on one of these loops, then spreads to the others.")

def slide_04(prs, F):
    sl = K.frame(prs, f"Oceans hold {F['ocean']}% of water; surface and other freshwater is {S}, and rivers and lakes within it only {RL}",
                 "Source: NOAA, The water cycle; USGS, Where is Earth's Water?; USGS, Is glacier ice a type of rock?. Derived: share of all water = 2.5% x share of freshwater; 1/150th of 1% = 0.0067%", 4, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"{F['ocean']}%", "oceans, share of all water", "NOAA"),
        (f"{F['saline']}%", "other saline water, share of all water", "NOAA"),
        (f"{F['usgs_ocean']}%", "oceans and inland seas, share of all water", "USGS, a different base, not mixed")], h=1.15)
    rows = [("Store", "Share of its parent store", "Share of all water", "Basis"),
            ("Freshwater", f"{F['fresh']}% of all water", f"{F['fresh']:.2f}%", "NOAA"),
            ("Glaciers and ice caps", f"{F['ice']}% of freshwater", f"{F['ice_total']:.2f}%", "2.5% x 68.7%, derived"),
            ("Groundwater", f"{F['gw']}% of freshwater", f"{F['gw_total']:.2f}%", "2.5% x 30.1%, derived"),
            ("Surface and other freshwater", f"{F['surf']}% of freshwater", S, "2.5% x 1.2%, derived"),
            ("Of which rivers and lakes", "about 1/150th of 1% of all water", RL, "USGS")]
    K.table(sl, 0.4, 2.85, 12.5, [3.9, 3.9, 2.2, 2.5], rows, rowh=0.38, size=14, hl={4, 5}, align_right_from=2)
    K.tb(sl, 0.4, 5.4, 12.5, 0.6, f"Groundwater at {F['gw_total']:.2f}% of all water is about {F['gw_x']}x the {S} slice and is tapped by wells, so {S} measures surface and other supply, not all usable water.", size=14)
    K.sowhat(sl, f"So what: remember {S}: the surface slice is tiny against {F['ocean']}% in the oceans, so small disturbances matter.")

def slide_05(prs, F):
    sl = K.frame(prs, "Warming makes rain less usable rather than scarcer: more in total, but in fewer, heavier falls with longer dry gaps",
                 "Source: NOAA, The water cycle; UCAR Center for Science Education, The Water Cycle and Climate Change; WMO, State of the Global Climate 2024 (14 Mar 2025)", 5, TOTAL)
    cyc(sl, [("Warmer air", "More evaporation worldwide"),
             ("More vapor held", "Air holds more before it condenses"),
             ("Rain, on average, rises", "Fewer, heavier falls"),
             ("Longer dry gaps", "Drought-prone places expected to dry further")],
        (0.4, 1.45, 7.4, 4.5), "Faster cycle")
    K.kpi_cards(sl, 8.1, 1.45, 4.8, [(f"{F['temp']} °C", f"2024 above 1850-1900, ±{F['tol']}; likely the first year above 1.5 °C", "WMO")], h=1.15)
    K.tb(sl, 8.1, 2.9, 4.8, 1.35, [[("Objection: the cycle is closed", True, K.NAVY)],
         "Water is conserved. What changes is when and where it arrives."], size=14, fill=K.LG)
    K.tb(sl, 8.1, 4.55, 4.8, 1.4, [[("Limit of the evidence", True, K.NAVY)],
         "One year is not a trend, and the sources give direction, not sized scenarios."], size=14, fill=K.LG)
    K.sowhat(sl, "So what: more total rain does not mean more water where and when it is needed; the shift is in timing and place.")

def slide_06(prs, F):
    sl = K.frame(prs, f"People act on every loop, and the pressure falls on surface and other freshwater, {S} of all water",
                 "Source: USGS, The Water Cycle (PNG); USGS, Where is Earth's Water?; IPCC AR6 WG1 ch. 8 (Hoekstra 2016); IPCC AR6 Annex VII", 6, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (S, "surface and other freshwater, share of all water", "NOAA, USGS; 2.5% x 1.2%"),
        (RL, "rivers and lakes, a subset of that slice", "USGS, 1/150th of 1%"),
        (f"{F['ppl']} billion", "people face severe water scarcity", "Hoekstra 2016, a separate measure")], h=1.2)
    rows = [("What we do", "Which loop it acts on", "Source"),
            ("Redirect rivers, build dams, drain wetlands", "Land surface: streamflow and storage", "USGS"),
            ("Supply homes; irrigate and graze livestock; power, mining, aquaculture", "Land and underground: water taken for use", "USGS"),
            ("Irrigation and rain wash fertilizer and pesticides into rivers and groundwater", "Quality of rivers and groundwater", "USGS")]
    K.table(sl, 0.4, 2.95, 12.5, [6.0, 5.0, 1.5], rows, rowh=0.62, size=14, hl={3})
    K.tb(sl, 0.4, 5.55, 12.5, 0.45, "The sources do not size what each action removes or pollutes; scarcity is measured separately.", size=14)
    K.sowhat(sl, "So what: climate is beyond a reader's reach, but how surface water is used and protected is a human choice.")

def slide_07(prs, F):
    sl = K.frame(prs, "Water is conserved but the usable slice is tiny, so track where and when it arrives and how it is used, not only how much falls",
                 "Source: USGS, Water Availability and Use; NOAA, The water cycle; NASA GISS, GISS Surface Temperature Analysis v4 (updated monthly); IPCC AR6 WG1 ch. 8 (Hoekstra 2016)", 7, TOTAL)
    cyc(sl, [("Check use", "USGS water use data"),
             ("Check flows", "NOAA rain and stream gages"),
             ("Check warming", "NASA GISS maps, monthly"),
             ("Act on use", "Homes, farms, industry, runoff")],
        (0.4, 1.45, 6.4, 4.5), "Follow and act")
    K.kpi_cards(sl, 7.1, 1.45, 5.8, [(S, "of all water is surface and other freshwater", "NOAA, USGS"),
                                     (f"{F['ppl']} billion", "face severe scarcity", "Hoekstra 2016")], h=1.15)
    K.bullets(sl, 7.1, 2.9, 5.8, 3.05, [
        "Readers: check who uses water in your area; USGS covers the US, DC and Puerto Rico",
        "Readers: follow rain and stream gage data from NOAA for timing, not just totals",
        "Readers: watch the monthly NASA GISS temperature maps for the warming that speeds the cycle",
        "Communities: cut fertilizer and pesticide runoff, since it reaches rivers and groundwater"],
        size=14, head="What to do and watch")
    K.sowhat(sl, "So what: follow use, flows and temperature in public data, and act on use and pollution, the part of the cycle people can change.")

prs = K.new_prs()
K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])