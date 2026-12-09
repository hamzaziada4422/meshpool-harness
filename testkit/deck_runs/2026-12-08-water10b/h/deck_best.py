import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.enum.text import MSO_ANCHOR

# ---- one dict of figures; every number on every slide is formatted from here ----
F = dict(oceans=96.5, fresh=2.5, ice=69, gw=30, fw_other=1, surface_water=71)
F['ice_gw'] = F['ice'] + F['gw']                       # 99
F['usable'] = F['fw_other'] / 100 * F['fresh']         # 0.025
F['other_all'] = round(100 - F['oceans'] - F['fresh'], 1)  # 1.0
def p(v, d=None):
    return (f"{v:g}" if d is None else f"{v:.{d}f}") + "%"

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')
TOTAL = 5
SRC_USGS_DIST = "USGS, The distribution of water on, in, and above the Earth"
SRC_USGS_CYC = "USGS, Water cycle"

def pick_icons(options):
    """Test icons on a scratch deck; return meanings only if every row has one."""
    try:
        s = K.new_prs()
        sl = s.slides.add_slide(s.slide_layouts[6])
        out = []
        for opts in options:
            got = None
            for m in opts:
                if K.icon(sl, m, 0.5, 0.5, 0.4):
                    got = m
                    break
            if got is None:
                return None
            out.append(got)
        return out
    except Exception:
        return None

def slide_01(prs, F):
    K.cover(prs,
            "Sun and gravity recycle water endlessly, but only %s is freshwater and warming strains when it arrives" % p(F['fresh']),
            "The water cycle explained | December 2026")

def slide_02(prs, F):
    sl = K.frame(prs, "Water recycles forever, but %s of it is in lakes, rivers and air, and warming changes when it arrives" % p(F['usable']),
                 "Source: %s; %s; Wikipedia, Water; Wikipedia, Effects of climate change on the water cycle (2021). %s = %s of %s (derived)" % (SRC_USGS_DIST, SRC_USGS_CYC, p(F['usable']), p(F['fw_other']), p(F['fresh'])),
                 2, TOTAL)
    K.kpi_cards(sl, 0.4, 1.45, 12.53, [
        (p(F['oceans']), "of Earth's water is in the oceans", "Share of all water; USGS"),
        (p(F['fresh']), "of Earth's water is freshwater", "Share of all water; USGS"),
        (p(F['usable']), "of all water is in lakes, rivers, air and life", "%s of %s, derived" % (p(F['fw_other']), p(F['fresh']))),
    ], h=1.15)
    rows = [
        ("Sun lifts, gravity returns, and the ground is a second route. ",
         "Solar energy lifts water as vapor; gravity brings it down as rain and snow and pulls it downhill; water that soaks in is stored, then returns to rivers, the ocean and springs."),
        ("Scarcity is about where water is stored, not how much exists. ",
         "%s of freshwater (%s ice plus %s groundwater) is locked in ice or underground; lakes, rivers, air and living things hold %s." % (p(F['ice_gw']), p(F['ice']), p(F['gw']), p(F['fw_other']))),
        ("Warming intensifies the cycle; it does not make it more generous. ",
         "Evaporation and precipitation rise, but with less snow, more rain, and floods and droughts that may become more frequent and more severe."),
    ]
    y = 2.9
    for i, (h, d) in enumerate(rows):
        K.badge(sl, 0.4, y + 0.15, 0.5, str(i + 1))
        K.tb(sl, 1.1, y, 11.83, 0.8, [[(h, True, K.NAVY), (d, False, K.NAVY)]], size=14,
             anchor=MSO_ANCHOR.MIDDLE, fill=K.LG)
        y += 1.1
    K.sowhat(sl, "So what: judge water security by how water is stored and managed, not only by how much rain falls.")

def slide_03(prs, F):
    sl = K.frame(prs, "Two forces run the whole cycle: the sun lifts water and gravity brings it back, over and under ground",
                 "Source: %s; Wikipedia, Water cycle (eight named fluxes). Volumes and residence times are not in these sources and are not estimated" % SRC_USGS_CYC,
                 3, TOTAL)
    K.tb(sl, 0.4, 1.45, 7.0, 0.35, "Six steps of one loop: the sun lifts (steps 1 and 2), gravity returns (steps 3 to 6)", size=14, bold=True, color=K.NAVY)
    stages = [
        ("Sun lifts", "Evaporation, transpiration, sublimation"),
        ("Vapor condenses", "Condensation forms clouds"),
        ("Gravity returns", "Precipitation: rain, snow, hail"),
        ("Water runs downhill", "Surface runoff to rivers and sea"),
        ("Water soaks in", "Infiltration and recharge store it"),
        ("Ground releases it", "Subsurface flow to rivers, sea, springs"),
    ]
    box = (0.4, 1.85, 7.0, 4.1)
    if not K.library(sl, 'cycle', stages, box=box):
        K.cycle(sl, *box, stages, center="Sun lifts, gravity returns")
    K.bullets(sl, 7.7, 1.45, 5.23, 4.5, [
        "Sun lifts: solar energy turns liquid water into vapor, which condenses into clouds",
        "Gravity returns: it pulls rain, snow and hail from clouds and drives water downhill on land",
        "The ground is a second route: water that soaks in is stored, then discharges into rivers, the ocean and springs",
        "Eight named fluxes sort into these two forces, so a reader needs the model, not the glossary",
        "Flow volumes and residence times for the two routes are not covered here",
    ], size=14, head="What the loop shows")
    K.sowhat(sl, "So what: remember two forces, not eight terms; rain that soaks in is not lost, it is stored and returns later.")

def slide_04(prs, F):
    sl = K.frame(prs, "Only %s of Earth's water sits in lakes, rivers, air and living things" % p(F['usable']),
                 "Source: %s; Wikipedia, Water (freshwater split). Other = 100 - %s - %s = %s, not itemised in the sources" % (SRC_USGS_DIST, p(F['oceans']), p(F['fresh']), p(F['other_all'])),
                 4, TOTAL)
    K.tb(sl, 0.4, 1.45, 4.1, 0.4, "Share of all water, %", size=14, bold=True, color=K.NAVY)
    K.tb(sl, 4.8, 1.45, 4.1, 0.4, "Share of freshwater, %", size=14, bold=True, color=K.NAVY)
    # horizontal bars plot first category at the bottom, so lists are reversed
    c1 = ["Other water", "Freshwater", "Oceans"]
    v1 = [F['other_all'], F['fresh'], F['oceans']]
    K.chart(sl, 0.4, 1.85, 4.1, 2.85, c1, [("Share of all water", v1)], colors=[K.NAVY], fmt='0.0"%"',
            horizontal=True, legend=False, point_colors=[K.MG, K.ACC, K.NAVY])
    c2 = ["Lakes, rivers, air, life", "Groundwater", "Glaciers and snow"]
    v2 = [F['fw_other'], F['gw'], F['ice']]
    K.chart(sl, 4.8, 1.85, 4.1, 2.85, c2, [("Share of freshwater", v2)], colors=[K.NAVY], fmt='0"%"',
            horizontal=True, legend=False, point_colors=[K.ACC, K.MG, K.NAVY])
    K.kpi_cards(sl, 0.4, 5.0, 8.5, [
        (p(F['fresh']), "freshwater share of all water", "USGS"),
        (p(F['ice_gw']), "of freshwater is ice or groundwater", "%s + %s" % (p(F['ice']), p(F['gw']))),
        (p(F['usable']), "of all water is surface and air", "%s x %s" % (p(F['fw_other']), p(F['fresh']))),
    ], h=1.0)
    K.bullets(sl, 9.2, 1.45, 3.73, 4.5, [
        "Water is not short, it is stored out of reach: oceans hold %s and cover about %s of the surface" % (p(F['oceans']), p(F['surface_water'])),
        "Groundwater, %s of freshwater, also feeds the rivers and springs we see" % p(F['gw']),
        "Ice and groundwater are %s of freshwater, so security rests on them as well as on rain" % p(F['ice_gw']),
        "Small shifts in storage act on a %s base" % p(F['usable']),
    ], size=14, head="What it means")
    K.sowhat(sl, "So what: water security depends on the ice and groundwater stores, because the share we see is only %s of all water." % p(F['usable']))

def slide_05(prs, F):
    sl = K.frame(prs, "Warming speeds up the cycle, but more rain does not mean more usable water",
                 "Source: Wikipedia, Effects of climate change on the water cycle (2021); Wikipedia, Water cycle (land use); Wikipedia, Water (%s ice share). Right column is our inference" % p(F['ice']),
                 5, TOTAL)
    K.tb(sl, 0.4, 1.45, 12.53, 0.35, "Four changes in a warmer climate, what the sources say and what we infer", size=14, bold=True, color=K.NAVY)
    rows = [
        ["Change", "What the sources say", "What it means for supply (our inference)"],
        ["Faster cycle", "Rising temperatures increase evaporation and lead to increases in precipitation",
         "More water moves through the cycle, not more water stored for us"],
        ["Snow turns to rain", "There will generally be less snowfall and more rainfall in a warmer climate",
         "Less snow tops up the ice store, which holds %s of freshwater" % p(F['ice'])],
        ["Floods and droughts", "Both may become more frequent and more severe, in different regions at different times",
         "A thin supply can arrive too fast in one place and too little in another"],
        ["Land use", "Urbanization, agricultural expansion and deforestation also alter the cycle",
         "A second lever beside temperature; the sources do not say how it changes soaking in"],
    ]
    icons = pick_icons([["temperature", "heat", "sun"], ["snow", "snowflake", "ice"],
                        ["flood", "rain", "water"], ["city", "land use", "building", "tree"]])
    rowh, ty = 0.8, 1.85
    if icons:
        tx, tw = 1.1, 11.83
        for i, m in enumerate(icons):
            K.icon(sl, m, 0.4, ty + rowh * (i + 1) + 0.15, 0.5)
    else:
        tx, tw = 0.4, 12.53
    cw = [2.4, tw * 0.42, 0]
    cw[2] = tw - cw[0] - cw[1]
    K.table(sl, tx, ty, tw, cw, rows, rowh=rowh, size=14,
            fmt={(1, 0): dict(bold=True), (2, 0): dict(bold=True), (3, 0): dict(bold=True), (4, 0): dict(bold=True),
                 (3, 2): dict(bold=True, color=K.ACC)})
    K.sowhat(sl, "So what: more rain is not more usable water; pay attention to how water is stored and managed, not only to how much falls.")

prs = K.new_prs()
for fn in (slide_01, slide_02, slide_03, slide_04, slide_05):
    fn(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])