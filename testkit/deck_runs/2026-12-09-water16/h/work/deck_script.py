import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.util import Inches
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.oxml.ns import qn

F = dict(ocean=96, fresh=2.5, ice=68, gw=30, lakes_km3=93100, total_km3=1386e6, w1900=600, w2017=3880,
         air=12900, precip=505000, p_ocean=398000, p_land=107000, ro_lo=38500, ro_hi=44200,
         scar_all=0.5, scar_month=4, gw_sole=2.5, days_air=9)
F['other'] = 100 - F['ice'] - F['gw']
F['growth'] = F['w2017'] / F['w1900']
F['days_calc'] = F['air'] / F['precip'] * 365
F['ocean_share'] = F['p_ocean'] / F['precip'] * 100
F['land_share'] = F['p_land'] / F['precip'] * 100
F['lakes_pct'] = F['lakes_km3'] / F['total_km3'] * 100
G = f"{F['growth']:.1f}x"
LR = "1/150th of 1%"
TOT = 7

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
prs = K.new_prs()

def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=14, bold=True, color=K.NAVY)

def rgb(c):
    return c if isinstance(c, RGBColor) else RGBColor.from_string(c)

def arrow(sl, x1, y1, x2, y2, col):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(col)
    c.line.width = Inches(0.035)
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn('a:tailEnd'), {'type': 'triangle'}))

def node(sl, x, y, w, h, text):
    K.tb(sl, x, y, w, h, text, size=14, bold=True, color=K.WHITE, fill=K.NAVY, align='center', anchor='middle')

def lab(sl, x, y, w, text, col):
    K.tb(sl, x, y, w, 0.3, text, size=12, bold=True, color=col, fill=K.WHITE, align='center', anchor='middle')

def slide_01(prs, F):
    K.cover(prs, "The water cycle never loses water, but the part people can reach is a sliver",
            "Water cycle explainer, December 2026", footer="December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, f"Water is never lost, but what people can reach is a sliver, and freshwater withdrawals are up {G} since 1900",
                 "Source: USGS, Where is Earth's Water?; USGS Professional Paper 1894E; withdrawal and scarcity estimates as cited on pages 4 and 6. 6.5x = 3,880 / 600 km3 a year", 2, TOT)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        (f"over {F['ocean']}%", "of all water is ocean", "share of all water"),
        (LR, "of all water is in lakes and rivers", f"about {F['lakes_pct']:.3f}% of all water"),
        (f"about {F['days_air']} days", "water stays in the air", "residence time, atmosphere"),
        (G, "freshwater withdrawals", "about 600 to 3,880 km3 a year, 1900 to 2017")], h=1.2)
    rows = [["Point", "What it says"],
            ["1  Where water sits", "Over 96% is ocean and 2.5% is fresh; lakes and rivers hold 1/150th of 1% of all water"],
            ["2  Groundwater", "About half of drinking water; freshwater withdrawals up 6.5x; pumped at unsustainable rates"],
            ["3  How it works", "Eight movements form one loop; air holds water about 9 days"],
            ["4  What it means", "Dams, land change and pumping alter local flows; 4 billion face scarcity 1+ months a year"]]
    K.table(sl, 0.4, 2.9, 12.5, [2.8, 9.7], rows, rowh=0.55, size=14)
    K.sowhat(sl, "So what: the cycle is not the constraint; keep groundwater pumping within refill and treat land and dam choices as water choices.")

def slide_03(prs, F):
    sl = K.frame(prs, f"Over 96% of Earth's water is ocean, and lakes and rivers hold only about {LR}",
                 "Source: USGS, Where is Earth's Water?; USGS Water Science School. Other = 100 - 68 - 30, a residual, not itemised. 93,100 / 1,386,000,000 km3 = 0.0067%", 3, TOT)
    sub(sl, 0.4, 1.4, 8.3, "Base 1: share of all water, %")
    K.kpi_cards(sl, 0.4, 1.75, 8.3, [
        (f"over {F['ocean']}%", "ocean, saline", "of all water"),
        (f"{F['fresh']}%", "fresh water", "of all water"),
        (f"about {F['lakes_pct']:.3f}%", "lakes and rivers", "of all water")], h=1.1)
    sub(sl, 0.4, 3.05, 4.1, "Base 2: share of fresh water only, %")
    K.chart(sl, 0.4, 3.35, 4.1, 2.65, ["Ice and glaciers (over)", "Groundwater"],
            [("Fresh water", [F['ice'], F['gw']])], fmt='0',
            point_colors=[K.NAVY, K.GREY], legend=False)
    K.kpi_cards(sl, 4.6, 3.5, 4.1, [(f"about {F['other']}%", "other fresh stores", "residual: 100 - 68 - 30")], h=1.3)
    K.bullets(sl, 9.0, 1.45, 3.9, 4.5, [
        "The two bases differ: the top row is all water, the chart is fresh water only",
        "Ice holds more than twice the fresh water that groundwater does (68% against 30%)",
        "Lakes and rivers total about 93,100 km3 of 1,386 million km3 of water",
        "Rivers are under 0.5% of surface freshwater (0.46% to 0.49%, sources differ)"],
        size=14, head="What the numbers say")
    K.sowhat(sl, "So what: the ocean total says little about what people can reach; protect the accessible stores.")

def slide_04(prs, F):
    sl = K.frame(prs, f"Groundwater is the hidden backstop for billions: half of drinking water, while freshwater withdrawals are up {G} since 1900",
                 "Source: global groundwater reference compilation (shares; withdrawals, 1900 'probably around 600' to 2017); USGS Professional Paper 1894E (25-30%). 6.5x = 3,880 / 600", 4, TOT)
    K.kpi_cards(sl, 0.4, 1.45, 12.5, [
        ("about 50%", "of drinking water", "from groundwater"),
        ("40%", "of irrigation water", "from groundwater"),
        ("a third", "of industrial water", "from groundwater"),
        (f"{F['gw_sole']} billion", "people rely solely on it", "basic daily needs")], h=1.15)
    sub(sl, 0.4, 2.85, 6.0, "Global freshwater withdrawals, km3 a year (all sources)")
    K.chart(sl, 0.4, 3.15, 6.0, 2.85, ["1900 (about)", "2017"], [("Withdrawals", [F['w1900'], F['w2017']])],
            fmt='#,##0', point_colors=[K.GREY, K.ACC], legend=False)
    K.bullets(sl, 6.7, 2.85, 6.2, 3.15, [
        f"Withdrawals rose {G} overall; the series covers all freshwater, not groundwater alone",
        "Groundwater is 25-30% of freshwater available to humans, a large share of what is reachable",
        "Separately, it is pumped at unsustainable rates for city, industry and farm demand",
        "The 2.5 billion with no other source are the most exposed"], size=14, head="What it means")
    K.sowhat(sl, "So what: treat groundwater as a balance that can be overdrawn, not a free reserve.")

def slide_05(prs, F):
    sl = K.frame(prs, f"Eight movements keep one loop turning, and the air is a conveyor, not a store: water stays up about {F['days_air']} days",
                 "Source: USGS, How Much Water is There on Earth? (12,900 km3 in the air); USGS Water Science School; global precipitation and river discharge estimates. 12,900 / 505,000 x 365 = 9.3 days", 5, TOT)
    sub(sl, 0.4, 1.12 + 0.0, 7.0, "") if False else None
    node(sl, 0.4, 1.5, 2.0, 0.7, "Cloud")
    node(sl, 4.6, 1.5, 2.2, 0.7, "Water vapour")
    node(sl, 0.4, 3.5, 1.8, 0.8, "Land surface")
    node(sl, 3.6, 3.5, 1.8, 0.8, "Ocean")
    node(sl, 5.9, 3.5, 1.5, 0.8, "Ice")
    node(sl, 0.4, 5.0, 2.4, 0.65, "Groundwater")
    A, B, C = K.GREY, K.NAVY, K.ACC
    arrow(sl, 4.4, 3.5, 5.0, 2.2, A); lab(sl, 4.85, 2.7, 1.1, "Evaporation", A)
    arrow(sl, 2.0, 3.5, 4.9, 2.2, A); lab(sl, 3.35, 2.4, 1.3, "Transpiration", A)
    arrow(sl, 6.6, 3.5, 6.3, 2.2, A); lab(sl, 6.4, 2.7, 1.0, "Sublimation", A)
    arrow(sl, 4.6, 1.85, 2.4, 1.85, B); lab(sl, 2.9, 1.5, 1.2, "Condensation", B)
    arrow(sl, 0.9, 2.2, 0.9, 3.5, B); lab(sl, 1.0, 2.7, 1.1, "Precipitation", B)
    arrow(sl, 2.2, 2.2, 3.8, 3.5, B); lab(sl, 2.9, 3.05, 1.1, "Precipitation", B)
    arrow(sl, 2.2, 3.9, 3.6, 3.9, C); lab(sl, 2.25, 3.55, 1.3, "Surface runoff", C)
    arrow(sl, 1.0, 4.3, 1.0, 5.0, C); lab(sl, 1.1, 4.5, 1.1, "Infiltration", C)
    arrow(sl, 2.8, 5.3, 4.3, 4.3, C); lab(sl, 3.5, 4.85, 1.5, "Subsurface flow", C)
    for i, (c, t) in enumerate([(A, "Water to air"), (B, "Air to ground"), (C, "On and under ground")]):
        K.rect(sl, 0.4 + i * 2.35, 5.82, 0.18, 0.18, c)
        K.tb(sl, 0.65 + i * 2.35, 5.74, 2.05, 0.3, t, size=12, color=K.NAVY)
    sub(sl, 7.6, 1.4, 5.3, "Annual precipitation, thousand km3")
    K.chart(sl, 7.6, 1.7, 5.3, 1.9, ["Over ocean", "Over land"],
            [("Rain", [F['p_ocean'] / 1000, F['p_land'] / 1000])], fmt='0', horizontal=True,
            point_colors=[K.NAVY, K.ACC], legend=False)
    K.bullets(sl, 7.6, 3.7, 5.3, 2.3, [
        f"Ocean gets {F['ocean_share']:.0f}% of the 505,000 km3, land {F['land_share']:.0f}% (derived)",
        "Evaporation plus transpiration is evapotranspiration: land water to air",
        f"Air holds 12,900 km3, or {F['days_calc']:.1f} days at the annual rain rate",
        "River runoff to the sea is 38,500-44,200 km3 a year"], size=14)
    K.sowhat(sl, "So what: the loop's speed is not the constraint; where water is held and how fast we draw it out is.")

def slide_06(prs, F):
    sl = K.frame(prs, "Dams, land change and pumping already alter local water flows, though the sources do not size the effect",
                 "Source: USGS Water Science School; global water cycle and groundwater reference compilation; scarcity estimates (0.5 and 4 billion people)", 6, TOT)
    rows = [["Human change", "What the sources say", "Sized?"],
            ["Deforestation, urbanization", "Alter landscapes and the water cycle", "No"],
            ["Dams, drains, sewers", "Dams change flow rates, quality, habitat", "No"],
            ["Groundwater pumping", "Pumped at unsustainable rates", "Not sized; 6.5x is all withdrawals"],
            ["Scarcity today", "Measured separately from the three above", "Yes: 0.5 and 4 bn"]]
    K.table(sl, 0.4, 1.45, 7.6, [2.1, 2.7, 2.8], rows, rowh=0.62, size=14)
    K.bullets(sl, 0.4, 4.7, 7.6, 1.3, [
        "No source gives how much scarcity land change causes, so none is claimed",
        "To size it: change in flow timing and draw rate per basin, managed against unmanaged"], size=14)
    sub(sl, 8.3, 1.4, 4.6, "People facing severe scarcity, billions")
    K.chart(sl, 8.3, 1.75, 4.6, 4.25, ["All year", "At least 1 month a year"],
            [("People", [F['scar_all'], F['scar_month']])], fmt='0.0',
            point_colors=[K.GREY, K.ACC], legend=False)
    K.sowhat(sl, "So what: land, dam and pumping choices are water choices; their link to shortage is not yet measured.")

def slide_07(prs, F):
    sl = K.frame(prs, f"Keep groundwater pumping within refill: {F['scar_month']} billion people already face scarcity at least one month a year",
                 "Source: scarcity estimates (4 billion, 0.5 billion); USGS, Where is Earth's Water?; global groundwater reference compilation. No IPCC data was found, so no climate case is given", 7, TOT)
    sub(sl, 0.4, 1.38, 12.5, "Two cases and the strongest objection")
    rows = [["Case", "What happens", "Basis"],
            ["Status quo", "Withdrawals keep rising; scarcity widens beyond 4 billion", "Condition, not forecast"],
            ["Managed use", "Pumping stays within refill; groundwater keeps supplying", "Condition, not forecast"],
            ["Objection: water is never lost", "True globally, but people use water where and when it is reachable", "4 billion, 1+ month"]]
    K.table(sl, 0.4, 1.7, 12.5, [3.4, 6.4, 2.7], rows, rowh=0.45, size=14, hl={2})
    sub(sl, 0.4, 3.6, 12.5, "What to do, and what to measure")
    rows2 = [["Action", "What to measure"],
             ["Keep groundwater pumping within refill", "Pumping against recharge, aquifer by aquifer; not yet sized"],
             ["Treat land, dam and pumping choices as water decisions", "Change in flow timing and draw rate, managed against unmanaged"],
             ["Source IPCC data before any climate claim", "Evaporation, rain intensity and glacier melt effects"]]
    K.table(sl, 0.4, 3.9, 12.5, [5.4, 7.1], rows2, rowh=0.45, size=14)
    K.sowhat(sl, "So what: the water is not lost, but it is not always reachable; pumping within refill is the decision to hold.")

for f in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    f(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])