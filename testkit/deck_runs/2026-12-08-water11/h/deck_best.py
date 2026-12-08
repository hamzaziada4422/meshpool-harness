import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K
from pptx.enum.text import MSO_ANCHOR

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# ---- one dict of figures, from the facts; derived values computed here ----
F = dict(ocean=96.5, fresh=2.5, saline=0.9, ice=68.7, gw=30.1, surf=1.2,
         total_bn=1.39, atm_days=16, gw_years=1400, irrig=40,
         corps=600, recl=300, tva=50)
F['surf_total'] = F['fresh'] * F['surf'] / 100                      # % of all water
F['surf_mkm3'] = F['total_bn'] * 1000 * F['surf_total'] / 100       # million km3
F['not_in_sight'] = F['ice'] + F['gw']                              # % of freshwater
F['ratio'] = round(F['gw_years'] * 365 / F['atm_days'], -3)         # groundwater vs atmosphere
TOTAL = 5
L, W = 0.4, 12.5


def sub(sl, x, y, w, text):
    K.tb(sl, x, y, w, 0.3, text, size=14, bold=True, color=K.NAVY)


def slide_01(prs, F):
    K.cover(prs, "Water moves, it does not vanish: the risk is timing and depletion of the slow store",
            "How the water cycle works and what it means for floods, droughts and scarcity | December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, "Water is not lost, but little is within reach and people and warming are changing its timing",
                 "Source: NOAA, The water cycle; NWRFC, Water Cycle; EVS Institute, Water's residence time (12 Dec 2025); "
                 "Wikipedia, Groundwater depletion (irrigation share, secondary source)", 2, TOTAL)
    K.kpi_cards(sl, L, 1.45, W, [
        (f"{F['surf_total']:.2f}%", "of Earth's water is surface freshwater",
         f"{F['fresh']}% freshwater x {F['surf']}% at the surface"),
        (f"{F['atm_days']} days vs {F['gw_years']:,}+ years", "refill time: atmosphere vs groundwater",
         "Groundwater figure is for low-development areas"),
        (f"~{F['irrig']}%", "of global irrigation is supported by groundwater",
         "Irrigation is the main cause of US groundwater loss")], h=1.1)
    rows = [
        ("1", "Scarcity is access, not absence",
         f"Oceans hold {F['ocean']}% of water; of freshwater only {F['surf']}% is at the surface, about {F['surf_total']:.2f}% of the total."),
        ("2", "Clocks differ, so the same use is routine from one store and lasting from another",
         f"The atmosphere refills in {F['atm_days']} days and rivers in a few; groundwater can take over {F['gw_years']:,} years."),
        ("3", "Timing is shifting, and the slow store takes the strain",
         "Dams slow rivers, sealed cities cut recharge, irrigation draws groundwater, and warmer air brings longer gaps and heavier rain."),
    ]
    y = 2.85
    for n, head, det in rows:
        K.badge(sl, L, y + 0.1, 0.5, n)
        K.tb(sl, 1.1, y, 11.8, 0.8, [[(head, True, K.NAVY)], det], size=14, anchor=MSO_ANCHOR.MIDDLE)
        y += 1.1
    K.sowhat(sl, "So what: ask of any water worry whether use outpaces refill; where it does, as with groundwater, protect the store.")


def slide_03(prs, F):
    sl = K.frame(prs, f"Only about {F['surf_total']:.2f}% of Earth's water is surface freshwater, so scarcity means access, not absence",
                 "Source: NOAA, The water cycle (pie charts); NASA Science, The Water Cycle (2010). "
                 f"Derived: {F['fresh']}% x {F['surf']}% = {F['surf_total']:.2f}% of {F['total_bn']} bn km3. Published shares sum to 99.9% (rounding)", 3, TOTAL)
    sub(sl, L, 1.4, 7.4, "Share of all Earth's water, %")
    K.chart(sl, L, 1.7, 7.4, 1.9, ["Oceans", "Freshwater", "Other saline water"],
            [("Share of all water", [F['ocean'], F['fresh'], F['saline']])],
            fmt='0.0"%"', horizontal=True, legend=False, point_colors=[K.GREY, K.NAVY, K.GREY])
    sub(sl, L, 3.65, 7.4, "Share of all freshwater, %")
    K.chart(sl, L, 3.95, 7.4, 2.0, ["Glaciers and ice caps", "Groundwater", "Surface and other freshwater"],
            [("Share of freshwater", [F['ice'], F['gw'], F['surf']])],
            fmt='0.0"%"', horizontal=True, legend=False, point_colors=[K.GREY, K.GREY, K.ACC])
    K.kpi_cards(sl, 8.0, 1.45, 4.9, [(f"{F['surf_total']:.2f}%", "of all water is surface freshwater",
                f"about {F['surf_mkm3']:.2f} million km3 of {F['total_bn']} billion km3")], h=1.15)
    K.bullets(sl, 8.0, 2.9, 4.9, 3.1, [
        f"Ice ({F['ice']}%) and groundwater ({F['gw']}%) hold {F['not_in_sight']:.1f}% of freshwater, out of sight rather than gone",
        "The water people see is the smallest slice, so it is the first to feel strain",
        "Shortage means too little of the right kind of water in the right place, not too little on the planet"],
        size=14, head="What it means")
    K.sowhat(sl, "So what: when a place runs short, ask where the usable water is stored and how fast it refills.")


def slide_04(prs, F):
    sl = K.frame(prs, f"Rivers refill in days, groundwater in {F['gw_years']:,}+ years: refill pace decides what use is sustainable",
                 "Source: NWRFC, Water Cycle (atmosphere 16 days, groundwater, interception, condensation); EVS Institute, "
                 f"Water's residence time (12 Dec 2025, rivers). {F['ratio']:,.0f}x = {F['gw_years']:,} yr x 365 / {F['atm_days']} days", 4, TOTAL)
    sub(sl, L, 1.4, 7.2, "Water cycle with the refill time of each pool")
    stages = [("Atmosphere: 16 days", "Sun lifts vapor; it condenses into dew, fog, clouds"),
              ("Rain lands", "Leaves and puddles catch it, soil takes it in, or it runs off"),
              ("Groundwater: 1,400+ years", "Low-development areas; withdrawals not replaced"),
              ("Rivers: a few days", "Respond fast to rain and seasons")]
    if K.library(sl, 'cycle', stages, box=(L, 1.75, 7.2, 4.25)) is None:
        K.cycle(sl, L, 1.75, 7.2, 4.25, stages, center='Water cycle')
    sub(sl, 7.9, 1.4, 5.0, "Refill time by store")
    K.table(sl, 7.9, 1.75, 5.0, [1.6, 1.7, 1.7],
            [("Store", "Refills in", "Behaves like"),
             ("Atmosphere", f"{F['atm_days']} days", "Income"),
             ("Rivers", "A few days", "Income"),
             ("Groundwater", f"{F['gw_years']:,}+ years", "Savings")],
            rowh=0.4, size=14, hl={3}, align_right_from=9)
    K.bullets(sl, 7.9, 3.6, 5.0, 2.4, [
        "Test any use: pace of use against pace of refill, not store size",
        "A drained river or sky is refilled by the next rains: that is rain timing",
        f"Groundwater refills about {F['ratio']:,.0f} times slower than the sky, so a withdrawal is a one-way spend"],
        size=14, head="The one test")
    K.sowhat(sl, "So what: spend the fast stores like income, and protect groundwater like savings.")


def slide_05(prs, F):
    sl = K.frame(prs, "Dams, sealed cities, irrigation and warmer air change water's timing and strain the slow store, not the supply",
                 "Source: NWRFC, Water Cycle (US dam counts); EVS Institute, Water's residence time (12 Dec 2025); NOAA, The water cycle; "
                 "Wikipedia, Groundwater depletion (irrigation, secondary source)", 5, TOTAL)
    sub(sl, L, 1.4, W, "Four forces, their evidence and the store each one strains")
    K.table(sl, L, 1.75, W, [1.9, 3.0, 5.0, 2.6],
            [("Force", "What changes", "Evidence", "Store under strain"),
             ("Dams", "Slow river flow, longer residence time",
              f"US: almost {F['corps']} Corps, nearly {F['recl']} Reclamation, over {F['tva']} TVA dams and reservoirs",
              "Rivers: slower"),
             ("Sealed cities", "More runoff, less infiltration",
              "Urban development reduces groundwater recharge",
              "Groundwater: less in"),
             ("Irrigation", "Draws on groundwater",
              f"About {F['irrig']}% of global irrigation uses groundwater; main cause of US storage loss",
              "Groundwater: more out"),
             ("Warmer air", "More vapor, lumpier rain",
              "Longer gaps and heavier rain; drought and wildfire when gaps lengthen",
              "Soil, reservoirs, aquifers")],
            rowh=0.85, size=14, hl={3})
    K.sowhat(sl, "So what: hold groundwater use near recharge and keep rain soaking in; aquifers, reservoirs and soil smooth a lumpier supply.")


prs = K.new_prs()
for fn in (slide_01, slide_02, slide_03, slide_04, slide_05):
    fn(prs, F)
print(K.lint(prs))
prs.save(os.environ['DECK_OUT'])