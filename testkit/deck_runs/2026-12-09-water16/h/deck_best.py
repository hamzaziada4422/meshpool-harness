import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = dict(ocean=96, fresh=2.5, ice=68, gw=30, lakes_pct=1/150, w1900=600, w2017=3880,
         air=12900, precip=505000, p_ocean=398000, p_land=107000, ro_lo=38500, ro_hi=44200,
         scar_all=0.5, scar_month=4, gw_sole=2.5, days_air=9)
F['other'] = 100 - F['ice'] - F['gw']
F['growth'] = F['w2017'] / F['w1900']
F['days_calc'] = F['air'] / F['precip'] * 365
F['ocean_share'] = F['p_ocean'] / F['precip'] * 100
F['land_share'] = F['p_land'] / F['precip'] * 100
G = f"{F['growth']:.1f}x"
LR = "1/150th of 1%"
TOT = 7

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()

def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=14, bold=True, color=K.NAVY)

def slide_01(prs, F):
    K.cover(prs, "The water cycle never loses water, but the part people can reach is a sliver",
            "Water cycle explainer, December 2026", footer="December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, f"Water keeps cycling, but lakes and rivers hold about {LR} of it and withdrawals are up {G}",
                 "Source: USGS Water Science School, Where is Earth's Water?; Wikipedia, Groundwater (withdrawals); Wikipedia, Water cycle (residence time); 6.5x = 3,880 / 600", 2, TOT)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"over {F['ocean']}%", "of all water is ocean", "share of ALL water"),
        (LR, "of all water is in lakes and rivers", "about 0.007% of ALL water"),
        (f"about {F['days_air']} days", "water stays in the air", "residence time, atmosphere"),
        (G, "freshwater withdrawals", "about 600 to 3,880 km3 a year, 1900 to 2017")], h=1.2)
    rows = [["Point", "What it says"],
            ["1  Where water sits", "Over 96% ocean, 2.5% fresh; lakes and rivers are a sliver of all water"],
            ["2  Groundwater", "About half of drinking water; withdrawals up 6.5x since 1900"],
            ["3  How it works", "Eight movements form one loop; air holds water about 9 days"],
            ["4  What it means", "Dams, land change, pumping alter local flows; 4 billion face scarcity 1+ months a year"]]
    K.table(sl, 0.4, 2.9, 12.5, [2.8, 9.7], rows, rowh=0.58, size=14)
    K.sowhat(sl, "So what: the cycle is not the constraint; where water is held and how fast we pump it out is.")

def slide_03(prs, F):
    sl = K.frame(prs, f"Over 96% of Earth's water is ocean, and lakes and rivers hold only about {LR}",
                 "Source: USGS, Where is Earth's Water? and USGS Water Science School. Other = 100 - 68 - 30, a residual, not itemised", 3, TOT)
    sub(sl, 0.4, 1.4, 4.1, "Share of ALL water, %")
    K.chart(sl, 0.4, 1.75, 4.1, 4.2, ["Ocean (over)", "Fresh", "Lakes, rivers (about)"],
            [("All water", [F['ocean'], F['fresh'], round(F['lakes_pct'], 3)])], fmt='0.0##',
            point_colors=[K.NAVY, K.GREY, K.ACC], legend=False)
    sub(sl, 4.6, 1.4, 4.1, "Share of FRESH water only, %")
    K.chart(sl, 4.6, 1.75, 4.1, 4.2, ["Ice (over)", "Ground", "Other (residual)"],
            [("Fresh water", [F['ice'], F['gw'], F['other']])], fmt='0',
            point_colors=[K.NAVY, K.GREY, K.MG], legend=False)
    K.bullets(sl, 9.0, 1.45, 3.9, 4.5, [
        "The two charts use different bases: all water on the left, fresh water on the right",
        "Ice holds more than twice the fresh water that groundwater does (68% against 30%)",
        "Lakes and rivers are about 0.007% of all water; 'the planet is covered in water' misleads",
        "Rivers are under 0.5% of surface freshwater (0.46% to 0.49%, sources differ)"],
        size=14, head="What the numbers say")
    K.sowhat(sl, "So what: the ocean total says little about what people can reach; protect the accessible stores.")

def slide_04(prs, F):
    sl = K.frame(prs, f"Groundwater supplies about half the world's drinking water, and freshwater withdrawals are up {G} since 1900",
                 "Source: Wikipedia, Groundwater (shares, withdrawals; 1900 is 'probably around 600'); USGS pp1894E (25-30%). 6.5x = 3,880 / 600", 4, TOT)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("about 50%", "of drinking water", "from groundwater"),
        ("40%", "of irrigation water", "from groundwater"),
        ("a third", "of industrial water", "from groundwater"),
        (f"{F['gw_sole']} billion", "people rely solely on it", "basic daily needs")], h=1.15)
    sub(sl, 0.4, 2.85, 6.0, "Global freshwater withdrawals, km3 a year (all sources)")
    K.chart(sl, 0.4, 3.15, 6.0, 2.85, ["1900 (about)", "2017"], [("Withdrawals", [F['w1900'], F['w2017']])],
            fmt='#,##0', point_colors=[K.GREY, K.ACC], legend=False)
    K.bullets(sl, 6.7, 2.85, 6.2, 3.15, [
        f"Withdrawals rose {G} overall; the series is all freshwater, not groundwater alone",
        "Groundwater is 25-30% of freshwater available to humans, so it is a large share of what is reachable",
        "It is pumped at unsustainable rates for city, industry and farm demand",
        "The 2.5 billion who have no other source are the most exposed"], size=14, head="What it means")
    K.sowhat(sl, "So what: treat groundwater as a balance that can be overdrawn, not a free reserve.")

def slide_05(prs, F):
    sl = K.frame(prs, f"Eight movements keep one loop turning, and water spends only about {F['days_air']} days in the air",
                 "Source: Wikipedia, Water cycle, Precipitation, List of rivers by discharge; USGS, How Much Water is There on Earth? 12,900 / 505,000 x 365 = 9.3 days", 5, TOT)
    K.cycle(sl, 0.4, 1.45, 6.6, 4.55, [
        ("Evaporation", "water to vapour"), ("Transpiration", "plants to air"),
        ("Condensation", "vapour to cloud"), ("Precipitation", "rain and snow"),
        ("Surface runoff", "over land to sea"), ("Infiltration", "into the ground"),
        ("Subsurface flow", "underground"), ("Sublimation", "ice to vapour")], center="Ocean, air, land")
    sub(sl, 7.2, 1.4, 5.7, "Annual precipitation, thousand km3")
    K.chart(sl, 7.2, 1.7, 5.7, 1.9, ["Over ocean", "Over land"],
            [("Rain", [F['p_ocean'] / 1000, F['p_land'] / 1000])], fmt='0', horizontal=True,
            point_colors=[K.NAVY, K.ACC], legend=False)
    K.bullets(sl, 7.2, 3.7, 5.7, 2.3, [
        f"Ocean gets {F['ocean_share']:.0f}% of the 505,000 km3, land {F['land_share']:.0f}% (derived)",
        "Evaporation plus transpiration is evapotranspiration, land water to air",
        f"Air holds 12,900 km3: {F['days_calc']:.1f} days at the annual rain rate",
        "River runoff to sea is 38,500-44,200 km3 a year"], size=14)
    K.sowhat(sl, "So what: the air is a conveyor, not a store; the loop order shown is illustrative, the steps run in parallel.")

def slide_06(prs, F):
    sl = K.frame(prs, "Dams, land change and pumping already alter local water flows, though the sources do not size the effect",
                 "Source: Wikipedia, Water cycle; Wikipedia, Water scarcity (0.5 and 4 billion); Wikipedia, Groundwater", 6, TOT)
    rows = [["Human change", "What the sources say", "Sized?"],
            ["Deforestation, urbanization", "Alter landscapes and the water cycle", "No"],
            ["Dams, drains, sewers", "Dams change flow rates, quality, habitat", "No"],
            ["Groundwater pumping", "Pumped at unsustainable rates", "Overall 6.5x"],
            ["Scarcity today", "Measured separately from the three above", "Yes, 0.5 / 4 bn"]]
    K.table(sl, 0.4, 1.45, 7.6, [2.4, 3.6, 1.6], rows, rowh=0.62, size=14)
    K.bullets(sl, 0.4, 4.7, 7.6, 1.3, [
        "No source gives how much scarcity land change causes, so none is claimed",
        "To size it: change in flow timing and draw rate per basin, managed against unmanaged"], size=14)
    sub(sl, 8.3, 1.4, 4.6, "People facing severe scarcity, billions")
    K.chart(sl, 8.3, 1.75, 4.6, 4.25, ["All year", "At least 1 month a year"],
            [("People", [F['scar_all'], F['scar_month']])], fmt='0.0',
            point_colors=[K.GREY, K.ACC], legend=False)
    K.sowhat(sl, "So what: land, dam and pumping choices are water choices; the link to shortage is not yet measured.")

def slide_07(prs, F):
    sl = K.frame(prs, f"Scarcity is about where water is held: {F['scar_month']} billion people face it at least one month a year",
                 "Source: Wikipedia, Water scarcity; USGS, Where is Earth's Water?; Wikipedia, Groundwater. No IPCC data was found, so no climate case is given", 7, TOT)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("4 billion", "face scarcity 1+ months a year", "Wikipedia, Water scarcity"),
        (LR, "of all water in lakes, rivers", "USGS"),
        (f"{F['days_air']} days", "in the air", "fast cycle"),
        ("half", "of drinking water is groundwater", "pumped unsustainably")], h=1.15)
    rows = [["Case", "What happens", "Basis"],
            ["Status quo", "Withdrawals keep rising; scarcity widens beyond 4 billion", "6.5x since 1900"],
            ["Managed use", "Pumping stays within refill; groundwater keeps supplying", "Condition, not forecast"],
            ["Objection: water is never lost", "True globally, but people use water where and when reachable", "4 billion, 1+ month"]]
    K.table(sl, 0.4, 2.85, 12.5, [3.4, 6.4, 2.7], rows, rowh=0.7, size=14, hl={2})
    K.sowhat(sl, "So what: manage groundwater within refill and treat land, dam and pumping choices as water decisions.")

for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])