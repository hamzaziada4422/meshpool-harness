import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {"ocean_share_pct": 96.5, "freshwater_share_pct": 2.5, "ice_share_freshwater_pct": 68.7, "groundwater_share_freshwater_pct": 30.1, "surface_freshwater_share_pct": 1.2, "lakes_share_surface_pct": 20.9, "rivers_share_surface_pct": 0.49, "earth_surface_water_cover_pct": 71.0, "total_water_volume_km3": 1386.0, "ocean_evaporation_km3": 450000.0, "land_evapotranspiration_km3": 70600.0, "atmospheric_water_vapor": 12900.0}

def slide_01(prs, F):
    # Figures from the canonical set; derived values computed here.
    fresh, ice, gw, surf = 2.5, 68.7, 30.1, 1.2
    ice_gw = round(ice + gw, 1)                 # 98.8% of freshwater
    surf_all = round(fresh * surf / 100, 3)     # 0.03% of all water (all surface freshwater)
    sub = (
        "Answer: the planet will not run out of water, but only %.1f%% of it is fresh, "
        "and %.1f%% of that is ice or groundwater. Lakes and streams alone hold 0.015%% "
        "of all water (the %.1f%% surface share of freshwater is about %.2f%% of all water "
        "and also counts swamps and soil moisture). Warming shifts snow to rain, "
        "so watch where and when water arrives. December 2026"
    ) % (fresh, ice_gw, surf, surf_all)
    K.cover(prs,
            "The water cycle: Earth never loses its water, but only 0.015% of it sits in lakes and streams",
            sub,
            footer="Sources: USGS Water Science School (Where is Earth's water; 332.5 million cubic miles); "
                   "Colorado State University Water Knowledge (0.015% lakes and streams); NASA Earth Observatory",
            sections=["How the loop moves water, never using it up",
                      "Where the water is: 2.5% fresh, mostly ice and groundwater",
                      "How fast it moves: 10 days in air, up to 10,000 years underground",
                      "Why it matters: warming and groundwater use"])

def slide_02(prs, F):
    sl = K.frame(prs, "Water is never used up, only moved: 2.5% is fresh, so timing and place decide who has enough",
                 "Source: USGS Water Science School; NOAA, The water cycle; NASA Science (2015, 2010); USGS, Evaporation and the Water Cycle (2019); Penn State METEO 300; AOS Wisconsin DataStreme (2004). Use share = 9,100 / 116,500 km3 a year (NASA, 2015). Figures rounded as published.", 2, 7)
    use_share = 9100 / 116500 * 100
    ice_gw = 68.7 + 30.1
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("2.5%", "of Earth's water is fresh", "ice 68.7% + groundwater 30.1% = %.1f%% of it" % ice_gw),
        ("0.015%", "sits in lakes and streams", "USGS and Colorado State estimate"),
        ("86%", "of evaporation is from oceans", "only about 10% of it falls on land"),
        ("%.1f%%" % use_share, "of land rain is used by people", "9,100 / 116,500 km3 a year"),
    ], h=1.25)
    rows = [
        ["", "Question", "Answer in numbers", "What it means"],
        ["1", "Where is the water?", "96.5% ocean, 2.5% fresh; 1.2% of fresh is at the surface", "Supply is a thin sliver, not a lost total"],
        ["2", "How fast does it move?", "About 10 days in air; up to 10,000 years in deep aquifers", "Rain refills quickly; deep stores do not"],
        ["3", "Who powers the loop?", "Oceans give 86% of evaporation; about 10% reaches land", "Water is moved by the sun, not consumed"],
        ["4", "What puts pressure on it?", "Warmer air holds 7% more vapor per degree; use is %.1f%% of land rain" % use_share, "Local, seasonal shortfalls, not a global one"],
    ]
    K.table(sl, 0.4, 2.95, 12.5, [0.5, 2.9, 5.4, 3.7], rows, rowh=0.55, size=14,
            fmt={(r, 0): dict(bold=True, color=K.ACC) for r in range(1, 5)})
    K.sowhat(sl, "So what: do not worry about water running out; watch where and when it arrives, and which stores people can reach.")

def slide_03(prs, F):
    import math
    # residence times from the facts (aos.wisc.edu DataStreme; USGS; BNID 115098); years x 365 = days
    D = dict(air=10, river=16, soil=91, aq=10000 * 365, ice=11500 * 365)
    ratio = D['aq'] / D['air']
    sl = K.frame(prs, "A water molecule spends about 10 days in the air but up to 10,000 years in a deep aquifer",
                 "Source: USGS, Evaporation and the Water Cycle (2019); DataStreme WES Week 3, aos.wisc.edu (2004); BNID 115098; USGS, The Atmosphere and the Water Cycle (2019). Years converted at 365 days; 3 months taken as 91 days.",
                 3, 7)
    K.tb(sl, 0.4, 1.45, 7.9, 0.5, "Average time a water molecule stays in each store, days, logarithmic scale (each gridline is 10 times the last)", size=12, color=K.GREY)
    rows = [("Atmosphere", D['air'], "9 to 10 days", K.NAVY),
            ("Rivers", D['river'], "16 days", K.MG),
            ("Topsoil groundwater", D['soil'], "about 3 months", K.MG),
            ("Deep aquifers", D['aq'], "up to 10,000 years", K.ACC),
            ("Polar ice and glaciers", D['ice'], "about 11,500 years", K.NAVY)]
    x0, w, y0, rh = 2.7, 4.2, 2.0, 0.66
    top = 7.0
    for k in range(8):
        gx = x0 + w * k / top
        K.rect(sl, gx, y0, 0.01, rh * 5, K.LG)
        K.tb(sl, gx - 0.4, y0 + rh * 5 + 0.02, 0.8, 0.25, f"{10**k:,}", size=10, color=K.GREY, align='center')
    for i, (name, d, lab, col) in enumerate(rows):
        y = y0 + i * rh
        K.tb(sl, 0.4, y, 2.25, rh, name, size=14, bold=True, anchor='middle', align='right')
        L = w * math.log10(d) / top
        K.rect(sl, x0, y + 0.1, L, rh - 0.2, col)
        K.tb(sl, x0 + L + 0.05, y, 1.9, rh, lab, size=12, bold=(col == K.ACC), anchor='middle')
    K.tb(sl, 0.4, 5.6, 7.9, 0.4,
         [[("Gap: ", True, K.ACC), (f"deep aquifer vs air = about {ratio:,.0f} times longer (10,000 yr x 365 / 10 days)", False, K.NAVY)]],
         size=14, anchor='middle')
    K.bullets(sl, 8.6, 1.45, 4.35, 4.5, [
        "The air turns over every 8 to 10 days yet holds only about 0.001% of Earth's water: rain is a fast, small flow",
        "Rivers renew about every 16 days and topsoil water in about 3 months, so surface supplies refill within a season",
        "Deep aquifers (up to 10,000 years) and polar ice (about 11,500 years) refill on timescales no person will see",
    ], size=14, head="What the speeds mean")
    K.sowhat(sl, "So what: a drought ends with the next rain, but water pumped from a deep aquifer or lost from ice is not replaced in human time.")

def _p04_figs(F):
    # Figures from the facts (NASA 2012, NOAA JetStream 2025, USGS, Colorado State)
    return dict(
        ocean_evap=86, ocean_rain=78, back_to_sea=90, to_land=10,
        atm_moist=90, heat=75, vol_mi3=332.5,
        ocean_share=F.get('ocean_share', 96.5),
        evap_ocean=F.get('evap_ocean', 450000),
        evap_land=F.get('evap_land', 70600),
    )

def _p04_figs(F):
    ev_o, ev_l = 450000, 70600      # km3/yr, ocean evaporation and land evapotranspiration
    pr_o, pr_l = 403500, 116500     # km3/yr, NASA 2015 precipitation over ocean and land
    return dict(
        ocean_evap=round(100.0 * ev_o / (ev_o + ev_l)),   # 86
        ocean_rain=round(100.0 * pr_o / (pr_o + pr_l)),   # 78
        back_to_sea=90, to_land=10, atm_moist=90, heat=75,
        vol_mi3=332.5, ocean_share=96.5, ev_o=ev_o, ev_l=ev_l)

def slide_04(prs, F):
    G = _p04_figs(F)
    sl = K.frame(
        prs,
        "Water is moved, not lost: oceans supply %d%% of evaporation, yet only about %d%% of it falls on land" % (G['ocean_evap'], G['to_land']),
        "Source: NASA Science, An Oceanographer and the Water Cycle (2012-09-19); NASA Science, Satellites track Earth's water movements (2015-07-08); NOAA JetStream, What a Cycle! (2025-03-20); USGS, Evaporation and the Water Cycle (2019); Colorado State Water Knowledge",
        4, 7)
    K.tb(sl, 0.4, 1.4, 7.4, 0.3,
         "The loop in its real sequence, ocean first (shares in % of Earth's water and of global evaporation)",
         size=14, bold=True, color=K.NAVY)
    stages = [
        ("Ocean: %.1f%% of water" % G['ocean_share'], "supplies %d%% of evaporation" % G['ocean_evap']),
        ("Evaporation", "sun-driven; carries ~%d%% of atmospheric heat transfer" % G['heat']),
        ("Condensation", "vapor forms clouds; evaporation gives ~%d%% of it" % G['atm_moist']),
        ("Precipitation", "ocean gets %d%% of rain; ~%d%% of ocean evaporation falls on land" % (G['ocean_rain'], G['to_land'])),
        ("Runoff and infiltration", "land water flows to rivers and soil"),
        ("Return to the sea", "rivers and groundwater refill the ocean"),
    ]
    K.cycle(sl, 0.4, 1.75, 7.4, 4.25, stages, center="Total fixed: %.1f million mi3" % G['vol_mi3'])
    K.bullets(sl, 8.1, 1.4, 4.8, 4.6, [
        "Oceans supply %d%% of global evaporation (%s of %s km3 a year, ocean plus land) and receive %d%% of rainfall" % (
            G['ocean_evap'], format(G['ev_o'], ','), format(G['ev_o'] + G['ev_l'], ','), G['ocean_rain']),
        "A little over %d%% of ocean evaporation falls straight back into the sea; only about %d%% is carried over land" % (G['back_to_sea'], G['to_land']),
        "Evaporation gives nearly %d%% of atmospheric moisture and carries about %d%% of the atmosphere's heat transfer" % (G['atm_moist'], G['heat']),
        "The same %.1f million cubic miles existed millions of years ago, so nothing is consumed" % G['vol_mi3'],
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: water never runs out; the real question is where and when the thin land share arrives.")

def slide_05(prs, F):
    sl = K.frame(prs, "Each degree of warming lets air hold 7% more vapor and shifts snow to rain, cutting summer storage",
                 "Source: Penn State METEO 300, Clausius-Clapeyron; Stott, PMC, 30 Mar 2023; NASA Knows Drought, 4 Sep 2026; Colorado State Water Knowledge (Doesken, 2013); WMO Glaciers and Ice Caps, 25 Feb 2025", 5, 7)
    K.tb(sl, 0.4, 1.3, 12.5, 0.3, "Size of the shift: four measured changes in the water cycle", size=14, bold=True)
    K.kpi_cards(sl, 0.4, 1.65, 12.5, [
        ("7%", "more vapor per 1 K", "Saturation vapor pressure"),
        ("8%", "more moisture in atmospheric rivers", "At 1.2 degrees of warming"),
        ("80%", "of Colorado surface supply (US example)", "Comes from melting snowpack"),
        ("273 bn t", "glacier loss a year", "2000-2023; about 0.75 mm a year of sea-level rise")], h=1.3)
    K.tb(sl, 0.4, 3.2, 12.5, 0.3, "From old pattern to new pattern", size=14, bold=True)
    rows = [["", "Old pattern", "Warming pattern", "Effect on supply"],
            ["Winter precipitation", "Falls as snow, stored", "More falls as rain, runs off", "Less water held for summer"],
            ["Snowmelt timing", "Melts in spring and summer", "Early heat melts it sooner", "Flow peaks before demand"],
            ["Storms", "Air holds less vapor", "Air holds about 7% more per 1 K", "Heavier storms, not more storage"],
            ["Glaciers", "Ice is a long-term store", "Ice shrinks 273 bn t a year", "Slow store drawn down"]]
    K.table(sl, 0.4, 3.55, 12.5, [2.4, 3.0, 3.6, 3.5], rows, rowh=0.44, size=14,
            fmt={(r, 2): dict(bold=True, color=K.ACC) for r in range(1, 5)})
    K.sowhat(sl, "So what: warming leaves the total water unchanged but moves it from snow to rain and from summer to winter, so expect timing risk.")

def slide_06(prs, F):
    land_p, use, gw = 116500, 9100, 204
    share = use / land_p * 100
    gw_vs_use = gw / use * 100
    sl = K.frame(prs, "People use under 8% of land rainfall, yet groundwater is drawn down 204 km3 a year",
                 "Source: NASA, Satellites track Earth's water movements, 8 Jul 2015 (land precipitation, human consumption); "
                 "Wada et al. 2012 via PMC6487836 (groundwater depletion); NOAA NESDIS, 15 May 2025 (US groundwater users); "
                 "AOS Wisconsin DataStreme (aquifer residence time)", 6, 7)
    K.tb(sl, 0.4, 1.4, 7.4, 0.35,
         "Annual global water flows, km3 per year (one zero-based scale; global estimates)", size=14, bold=True)
    K.chart(sl, 0.4, 1.8, 7.4, 3.3,
            ["Groundwater depletion", "Human consumption", "Land precipitation"],
            [("km3 per year", [gw, use, land_p])],
            fmt='#,##0', horizontal=True, legend=False,
            point_colors=[K.ACC, K.NAVY, K.MG])
    K.tb(sl, 0.4, 5.15, 7.4, 0.85,
         [f"Depletion of {gw} km3 is {gw_vs_use:.1f}% of the {use:,} km3 people consume: a small flow, "
          "but it comes from storage that rain does not refill.",
          "Land precipitation datasets range from 92,600 to 126,600 km3, so all bars are estimates."],
         size=12)
    K.bullets(sl, 8.1, 1.4, 4.85, 4.6, [
        "Groundwater is drawn down faster than rain refills it in some places, so averages hide shortfalls",
        "145 million Americans, one third of the population, drink tap water from groundwater; 43 million more use private wells",
        "Deep aquifers hold water up to 10,000 years, so one wet season does not refill them",
        "Counter-argument: the under-8% share is a global average; rain falls unevenly and often where it cannot be stored"],
        size=14, head="What it means")
    K.sowhat(sl, "So what: the risk is local, not global. Find out whether your own supply is groundwater and whether it is being refilled.")

def slide_07(prs, F):
    share = 9100 / 116500 * 100  # human use / land precipitation, km3 per year
    sl = K.frame(prs, "Water is never lost, but only 0.015% sits in lakes and streams: learn where your supply comes from and when it arrives",
                 "Source: USGS Water Science School; NASA (2015) water-cycle study; NOAA; Wada et al. 2012 via PMC; figures as on pages 3 to 6", 7, 7)
    K.tb(sl, 0.4, 1.4, 12.5, 0.35, "Four conclusions from this explainer and the check each one gives you", size=14, bold=True, color=K.NAVY)
    rows = [
        ["Conclusion", "Key number", "What you can do", "Trigger"],
        ["1. Slow storage is not refilled by the next rain", "10 days air; up to 10,000 years deep aquifer",
         "Find out if your tap water comes from a river or reservoir (weeks) or deep groundwater", "Your next water quality report"],
        ["2. Water is moved, not lost", "86% of evaporation from oceans; about 10% falls on land",
         "Ask where and when rain arrives, not whether water exists", "A local drought notice"],
        ["3. Warming changes form and timing", "7% more vapor per degree; Colorado about 80% from snowpack",
         "If your supply is snowmelt, follow spring snowpack reports", "A low-snowpack report"],
        ["4. A global average hides local shortfalls", "Use under %.0f%% of land rain; groundwater down 204 km3 a year" % (share + 0.5),
         "On groundwater or a private well, ask your utility or state agency about aquifer levels", "Falling well levels or new limits"],
    ]
    K.table(sl, 0.4, 1.8, 12.5, [3.2, 3.0, 4.2, 2.1], rows, rowh=0.85, size=14, hl={0})
    K.tb(sl, 0.4, 5.72, 12.5, 0.3,
         "Share of land rain: 9,100 km3 used / 116,500 km3 land precipitation = %.1f%% a year (global estimate; datasets differ)." % share,
         size=10, color=K.GREY)
    K.sowhat(sl, "So what: the risk is where and when water arrives, not the total, so check your own source and its season.")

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
