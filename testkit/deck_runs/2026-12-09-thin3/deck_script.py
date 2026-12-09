import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    K.cover(
        prs,
        "The water cycle: how Earth's water is recycled and what is changing it",
        "A short explainer for a general audience",
    )

def slide_02(prs, F):
    P = dict(ocean=96.5, fresh=2.5, ice=68.7, gw=30.1, sea_cm=17, surf=275.0, gwd=79.3, evap=90)
    P["use"] = round(P["surf"] + P["gwd"], 1)
    P["icegw"] = round(P["ice"] + P["gw"], 1)

    title = ("Earth's water is endlessly recycled by a sun-powered loop of evaporation, condensation, "
             "precipitation and runoff; nearly all of it is salty ocean water, and the small share of usable "
             "fresh water is what people depend on and are now disturbing.")
    src = ("Source: NOAA, The water cycle (accessed 2026); USGS Water Science School (accessed 2026); "
           "NASA Science, The Water Cycle (2010); IPCC AR5 (2014). "
           "Ice plus groundwater: 68.7 + 30.1 = 98.8% of fresh water. "
           "US use: 275 + 79.3 = 354.3 bn gal/day (2010)")
    sl = K.frame(prs, title, src, 2, 8)

    rows = [
        ["Finding", "Key number", "Evidence"],
        ["Almost all water is salty ocean", f"{P['ocean']}%",
         f"Share of all Earth's water in the oceans; fresh water is only {P['fresh']}% of all water"],
        ["The sun powers the loop; oceans are the engine", f"Nearly {P['evap']}%",
         "Share of atmospheric moisture from evaporation off oceans, seas and lakes; plants add most of the rest"],
        ["Water sits long in ice and groundwater", f"{P['icegw']}%",
         "Share of all fresh water held as ice or groundwater, so little is in the fast-moving air and rivers"],
        ["Rain, snow and rivers close the loop", f"{P['sea_cm']} cm",
         "Sea level rise in the 20th century, as runoff from land refilled the oceans"],
        ["People and warming are changing it", f"{P['use']} bn gal/day",
         "US water withdrawals in 2010 (275 surface + 79.3 groundwater); IPCC AR5 expects a more intense cycle"],
    ]
    fmt = {(r, 1): dict(bold=True, color=K.NAVY) for r in range(1, 6)}
    fmt[(1, 1)] = dict(bold=True, color=K.ACC)
    K.table(sl, 0.4, 1.45, 12.5, [3.7, 2.3, 6.5], rows, rowh=0.72, size=14, fmt=fmt)
    K.sowhat(sl, "So what: the loop never runs dry, but the fresh share people rely on is tiny and is being disturbed.")

def slide_03(prs, F):
    ocean, fresh, saline = 96.5, 2.5, 0.9
    ice, gw, surf = 68.7, 30.1, 1.2
    permafrost, lakes, soil, atm, swamps, rivers, living = 69.0, 20.9, 3.8, 3.0, 2.6, 0.49, 0.26
    salty = ocean + saline
    ice_gw = ice + gw
    lr_fresh = surf * (lakes + rivers) / 100      # % of fresh water in lakes and rivers
    lr_total = fresh * lr_fresh / 100             # % of all water in lakes and rivers
    src = ("Source: NOAA, The water cycle; USGS Water Science School, How Much Water is There on Earth? "
           f"Arithmetic: {ocean}% + {saline}% = {salty:.1f}%; {ice}% + {gw}% = {ice_gw:.1f}%; "
           f"{surf}% x ({lakes}% + {rivers}%) = {lr_fresh:.2f}%; {fresh}% x {lr_fresh:.2f}% = {lr_total:.4f}%")
    sl = K.frame(prs, f"Oceans hold {ocean}% of Earth's water and only {fresh}% is fresh, "
                      "so the lakes and rivers people use are a sliver", src, 3, 8)
    lw = 6.4
    xr = 0.4 + lw + 0.3
    wr = 12.93 - xr

    def head(x, y, w, t, unit):
        K.tb(sl, x, y, w, 0.35, [[(t, True, K.NAVY), ("  |  " + unit, False, K.GREY)]], size=14)

    # panel 1: all water
    head(0.4, 1.45, lw, "Where all of Earth's water is", "% of total water")
    K.chart(sl, 0.4, 1.8, lw, 1.775, ["Oceans", "Other saline water", "Fresh water"],
            [("Share of total water", [ocean, saline, fresh])], fmt='0.0', horizontal=True,
            legend=False, point_colors=[K.GREY, K.GREY, K.ACC])
    # panel 2: fresh water split
    head(0.4, 3.875, lw, "Where the fresh water is", "% of all fresh water")
    K.chart(sl, 0.4, 4.225, lw, 1.775, ["Glaciers and ice caps", "Groundwater", "Surface and other"],
            [("Share of fresh water", [ice, gw, surf])], fmt='0.0', horizontal=True,
            legend=False, point_colors=[K.GREY, K.GREY, K.ACC])
    # panel 3: surface and other fresh water
    head(xr, 1.45, wr, "What the surface fresh water is", "% of surface and other fresh water")
    K.chart(sl, xr, 1.8, wr, 2.0,
            ["Ground ice, permafrost", "Lakes", "Soil moisture", "Atmosphere", "Swamps, marshes",
             "Rivers", "Living things"],
            [("Share of surface fresh water", [permafrost, lakes, soil, atm, swamps, rivers, living])],
            fmt='0.0', horizontal=True, legend=False,
            point_colors=[K.GREY, K.ACC, K.GREY, K.GREY, K.GREY, K.ACC, K.GREY])
    K.bullets(sl, xr, 4.1, wr, 1.9, [
        f"Salty water is {salty:.1f}% of the total (oceans {ocean}% plus other saline {saline}%); fresh water is {fresh}%",
        f"Ice and groundwater hold {ice_gw:.1f}% of fresh water; only {surf}% is at the surface",
        f"Lakes and rivers are {lr_fresh:.2f}% of fresh water, or {lr_total:.4f}% of all water",
    ], size=14)
    K.sowhat(sl, "So what: the water people can easily reach is a tiny sliver of the total, so it needs careful use.")

def slide_04(prs, F):
    # Figures from the facts (NASA Science, 1 Oct 2010; NASA Scientific Visualization Studio, 21 Jan 2015)
    P = dict(water_bodies=90, land_other=15, heat=75)
    P["ocean_low"] = 100 - P["land_other"]      # 85, arithmetic on the 15% land share
    P["rest"] = 100 - P["water_bodies"]         # 10, the remainder after the 90% water-body share
    sl = K.frame(
        prs,
        "Oceans and other water bodies supply %d-%d%% of the water entering the air, so the sun-heated sea sets the pace of the cycle"
        % (P["ocean_low"], P["water_bodies"]),
        "Source: NASA Science, The Water Cycle, 1 Oct 2010; NASA Scientific Visualization Studio, The Water Cycle, 21 Jan 2015. "
        "85% = 100% minus the 15% land share; 10% = 100% minus the 90% water-body share.",
        4, 8)
    K.tb(sl, 0.4, 1.45, 6.6, 0.3, "Four stages of the loop, all driven by solar heat", size=14, bold=True)
    K.cycle(sl, 0.4, 1.8, 6.6, 4.2, [
        ("Evaporation", "Sun warms oceans and lakes"),
        ("Condensation", "Vapour cools into clouds"),
        ("Precipitation", "Rain and snow fall"),
        ("Runoff", "Rivers return water to sea"),
    ], center="Solar energy")
    K.tb(sl, 7.3, 1.45, 5.6, 0.3, "Source of water entering the atmosphere, % of total", size=14, bold=True)
    K.kpi_cards(sl, 7.3, 1.8, 5.6, [
        ("~%d%%" % P["water_bodies"], "Oceans, seas, lakes, rivers", "2010 estimate"),
        ("~%d%%" % P["land_other"], "Land and plants", "2015 estimate"),
    ], h=1.15)
    K.bullets(sl, 7.3, 3.25, 5.6, 2.75, [
        "Evaporation from oceans, seas, lakes and rivers gives nearly %d%% of atmospheric moisture" % P["water_bodies"],
        "Most of the remaining %d%% is released by plants through transpiration" % P["rest"],
        "A second estimate puts land and plants at about %d%%, so oceans and water bodies supply %d-%d%% either way"
        % (P["land_other"], P["ocean_low"], P["water_bodies"]),
        "Evaporation carries about %d%% of the heat transferred through the atmosphere" % P["heat"],
    ], size=14)
    K.sowhat(sl, "So what: the oceans set the pace of the cycle, so changes at the sea surface reach every cloud and river.")

def slide_05(prs, F):
    d = dict(atm_days=8.9, atm_sd=0.4, wet_yr=5, lake_yr=17, gw_yr=1400, days_yr=365,
             vap_km3=12900, evap_day_km3=1170, noaa_atm_days=16, ice_pct=68, ice_km3=29200000)
    atm_yr = d['atm_days'] / d['days_yr']
    turn = d['vap_km3'] / d['evap_day_km3']
    mult = lambda yrs: yrs * d['days_yr'] / d['atm_days']
    title = (f"Air passes water on in about {d['atm_days']:.0f} days, but groundwater can take over "
             f"{d['gw_yr']:,} years to renew, so what we draw from it is not replaced in a lifetime")
    sl = K.frame(
        prs, title,
        "Source: NOAA NWRFC, Water Cycle; science.gov residence-time studies; USGS, How Much Water is There on Earth? "
        f"Multiples: years x {d['days_yr']} / {d['atm_days']} days; turnover: {d['vap_km3']:,} km3 / {d['evap_day_km3']:,} km3 per day",
        5, 8)
    K.tb(sl, 0.4, 1.45, 6.3, 0.35, ["Average residence time of water, years (bars to scale)"],
         size=14, bold=True, color=K.NAVY)
    cats = [f"Atmosphere ({d['atm_days']} days)", f"Wetlands ({d['wet_yr']} years)",
            f"Lakes ({d['lake_yr']} years)", f"Deep groundwater (over {d['gw_yr']:,} years)"]
    vals = [atm_yr, d['wet_yr'], d['lake_yr'], d['gw_yr']]
    K.chart(sl, 0.4, 1.85, 6.3, 4.1, cats, [("Residence time, years", vals)],
            colors=[K.GREY], horizontal=True, legend=False, labels=False,
            point_colors=[K.GREY, K.GREY, K.GREY, K.ACC])
    rows = [["Reservoir", "Residence time", "Times the air"],
            ["Atmosphere", f"{d['atm_days']} days", "1x"],
            ["Wetlands", f"{d['wet_yr']} years", f"{round(mult(d['wet_yr']), -1):,.0f}x"],
            ["Lakes", f"{d['lake_yr']} years", f"{round(mult(d['lake_yr']), -1):,.0f}x"],
            ["Deep groundwater", f"over {d['gw_yr']:,} years", f"about {round(mult(d['gw_yr']), -3):,.0f}x"]]
    K.table(sl, 7.0, 1.45, 5.9, [2.1, 2.0, 1.8], rows, rowh=0.4, size=14, hl={4},
            align_right_from=1)
    K.bullets(sl, 7.0, 3.6, 5.9, 2.4, [
        f"The air holds {d['vap_km3']:,} km3 and {d['evap_day_km3']:,} km3 enter it daily: a turnover of about {turn:.0f} days",
        f"Studies give {d['atm_days']} ± {d['atm_sd']} days (8-10 traditional); NOAA gives {d['noaa_atm_days']} days",
        f"Ice holds over {d['ice_pct']}% of fresh water, {d['ice_km3']/1e6:.1f} million km3 (USGS)",
        "Ocean and ice-cap residence times are not in the sources used, so they are not charted",
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: the air passes water on within weeks, while groundwater and ice release it over centuries, so overuse of them is not quickly undone.")

def _p06_figs():
    # Sourced inputs (USGS, NASA) and arithmetic on them
    day = 17.7                      # USGS: lower 48 states, km3 of precipitation per day
    year = day * 365                # 6,460.5 km3 per year
    rivers = 2120                   # USGS: volume held in all rivers, km3
    days_in_rivers = rivers / day   # about 120 days of lower-48 precipitation
    return day, year, rivers, days_in_rivers, 17

def _p06_calc():
    day = 17.7            # km3 of precipitation per day, lower 48 states (USGS)
    year = day * 365      # annual total, arithmetic on the USGS daily figure
    rivers = 2120         # km3 held in all rivers (USGS)
    total = 1386e6        # km3 of all Earth's water (USGS)
    share = rivers / total * 100
    sea_cm = 17           # sea level rise in the twentieth century (NASA)
    return day, year, rivers, share, sea_cm

def slide_06(prs, F):
    day, year, rivers, share, sea_cm = _p06_calc()

    sl = K.frame(
        prs,
        f"Rivers hold almost nothing yet carry the land's surplus to the sea, which rose {sea_cm} cm in a century",
        "Source: USGS, How Much Water is There on Earth?; NASA Science, The Water Cycle (2010). "
        f"Annual precipitation = {day} km3 x 365; river share = {rivers:,} / 1,386 million km3. "
        "Global precipitation and runoff totals are not in the sourced facts.",
        6, 8)

    steps = [
        ("1 Rain and snow fall", "Clouds release water as rain or snow over oceans and land"),
        ("2 Runoff and infiltration", "On land, water runs off mountains into rivers or soaks into soil"),
        ("3 Rivers flow downhill", "Rivers collect the land's surplus and carry it toward the sea"),
        ("4 The sea is refilled", "Runoff largely replenishes the oceans, which evaporation draws on again"),
    ]
    used = K.library(sl, "process_flow", steps, box=(0.4, 1.45, 12.5, 2.1))
    if not used:
        K.chevrons(sl, 0.4, 1.45, 12.5, steps)

    K.kpi_cards(sl, 0.4, 3.85, 7.3, [
        (f"{day:.1f} km\u00b3", "Rain and snow per day, lower 48 US states", "USGS"),
        (f"{year:,.0f} km\u00b3", "The same precipitation over one year", f"{day} km\u00b3 x 365 days"),
        (f"{rivers:,} km\u00b3", "Water held in all of Earth's rivers", f"{share:.5f}% of all water"),
    ], h=2.15)

    K.bullets(sl, 7.9, 3.85, 5.0, 2.15, [
        f"The lower 48 states receive about {year:,.0f} km\u00b3 of rain and snow a year",
        f"All rivers hold {rivers:,} km\u00b3, {share:.5f}% of Earth's water: a conduit, not a store",
        f"Runoff largely refills the oceans; sea level rose about {sea_cm} cm in the twentieth century",
    ], size=14, head="What the numbers say")

    K.sowhat(sl, "So what: rivers are a thin, fast conduit that closes the loop by returning the land's surplus to the sea.")

def slide_07(prs, F):
    # Figures come from the facts (IPCC AR6 WGI Ch. 8; NASA Science 2010; UCAR).
    # Total withdrawals and warming to date are not in the facts, so they are left out.
    P = dict(cc=7, mean_lo=1, mean_hi=3, gw_lo=100, gw_hi=300, sea_cm=17, heat=90, expand=75)
    src = ("Source: IPCC AR6 WGI Chapter 8 (Bierkens and Wada 2019); NASA Science, The Water Cycle (2010); "
           "UCAR Center for Science Education")
    sl = K.frame(prs, "Each degree of warming loads the air with %d%% more water while irrigation drains %d-%d km3 of groundwater a year"
                 % (P['cc'], P['gw_lo'], P['gw_hi']), src, 7, 8)
    K.tb(sl, 0.4, 1.45, 7.4, 0.4,
         ["Pressure loop: effect per 1°C of warming, % and km3 a year"],
         size=14, bold=True, color=K.NAVY)
    stages = [
        ("Ocean absorbs heat", "Over %d%% of excess heat since 1955" % P['heat']),
        ("Air holds more", "About %d%% more vapour per 1°C" % P['cc']),
        ("Rain turns heavier", "Daily extremes near %d%% per 1°C" % P['cc']),
        ("Stores shrink", "Sea up %d cm; groundwater down %d-%d km3 a year" % (P['sea_cm'], P['gw_lo'], P['gw_hi'])),
    ]
    K.cycle(sl, 0.4, 1.9, 7.4, 4.1, stages, center="Cycle under pressure")
    K.kpi_cards(sl, 8.1, 1.45, 4.8, [
        ("%d%%" % P['cc'], "more vapour", "per 1°C"),
        ("%d-%d%%" % (P['mean_lo'], P['mean_hi']), "mean rain", "per 1°C"),
        ("%d-%d" % (P['gw_lo'], P['gw_hi']), "km3 a year", "groundwater lost"),
    ], h=1.3)
    K.bullets(sl, 8.1, 2.95, 4.8, 3.05, [
        "Daily extreme rain is expected to rise close to %d%% per 1°C, while global mean rain rises only %d-%d%% (IPCC AR6, AR5)" % (P['cc'], P['mean_lo'], P['mean_hi']),
        "Irrigation in drylands drives groundwater depletion of about %d-%d km3 a year (Bierkens and Wada, 2019)" % (P['gw_lo'], P['gw_hi']),
        "Sea level rose about %d cm in the 20th century; thermal expansion explains about %d%% of future rise" % (P['sea_cm'], P['expand']),
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: plan for heavier downpours and protect groundwater, because warming adds rain in bursts, not in total.")

def slide_08(prs, F):
    sl = K.frame(prs,
                 "Protecting the small share of usable fresh water starts with knowing how the loop renews it",
                 "Source: NOAA, The water cycle; NASA Science, The Water Cycle (2010); USGS Water Science School; IPCC AR6 WGI Chapter 8",
                 8, 8)
    K.tb(sl, 0.4, 1.4, 6.6, 0.35, "Five findings, one loop: from ocean store to human pressure and back", size=14, bold=True, color=K.NAVY)
    K.cycle(sl, 0.4, 1.8, 6.6, 4.2, [
        ("Ocean store", "96.5% of all water"),
        ("Sun-driven evaporation", "Nearly 90% of air moisture"),
        ("Fast air, slow storage", "Days in air, long in ice"),
        ("Rain, snow, runoff", "Rivers return the surplus"),
        ("Human pressure", "About 7% more moisture per 1°C"),
    ], center="Water cycle")
    K.bullets(sl, 7.3, 1.45, 5.6, 4.5, [
        "Treat fresh water as scarce: it is only 2.5% of Earth's water, and 68.7% of that is ice",
        "Protect surface water and rivers: surface water is about 1.2% of fresh water, rivers 0.49% of that",
        "Plan for heavier rain and longer dry spells: each 1°C of warming adds about 7% atmospheric moisture",
        "Watch groundwater, 30.1% of fresh water: its storage trend is still uncertain (IPCC AR6)",
    ], size=14, head="What to do next")
    K.sowhat(sl, "So what: the cycle never runs out of water, but usable fresh water is a sliver, so manage it with the loop in mind.")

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
run(slide_08)
try:
    print(K.lint(prs))
except Exception:
    pass
prs.save(os.environ['DECK_OUT'])
