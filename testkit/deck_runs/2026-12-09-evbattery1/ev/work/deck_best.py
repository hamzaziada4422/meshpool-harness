import os, sys
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

K.set_theme(primary='1B2A4A', accent='D96B00', font='Calibri')

# One dict of figures; every number on every slide is formatted from here.
F = dict(
    li_ext_au=53, li_ext_cl=24, li_ext_cn=10,
    li_prod_cn=56, li_prod_cl=32, li_prod_ar=11,
    cell=80, cathode=85, anode=90,
    lfp=989.27, nca=400.37, nmc811=201.80, nmc523=90.21, nmc622=81.66,
    pack25=108, pack_cn25=84, pack26=117, pack26_chg=5, eu26=130, eu26_chg=4,
    na_cell=80, lfp_cell=58, catl24=37.9, byd24=17.2,
    ctp_lo="140-150", ctp_hi=200,
)
F['li_ext3'] = F['li_ext_au'] + F['li_ext_cl'] + F['li_ext_cn']
F['gap'] = F['pack25'] - F['pack_cn25']
F['lfp_x'] = F['lfp'] / F['nca']
F['top2'] = F['catl24'] + F['byd24']
TOTAL = 7
SRC_WIKI = "Lithium-ion battery (Wikipedia, citing 2021 data)"


def sub(sl, text, x=0.4, w=7.6):
    K.tb(sl, x, 1.45, w, 0.35, [text], size=14, color=K.GREY)


def slide_01(prs, F):
    K.cover(prs, "EV battery supply chain: China holds about %d%% of cells, and policy is becoming the larger driver of raw-material supply" % F['cell'],
            "Board briefing, December 2026")


def slide_02(prs, F):
    sl = K.frame(prs, "The battery chain is concentrated downstream and steered by policy, so exposure sits in processing, not mining",
                 "Source: %s; BloombergNEF, 1 Dec 2026; EVE Energy (Wikipedia), 2024 market shares" % SRC_WIKI, 2, TOTAL)
    K.chevrons(sl, 0.4, 1.45, 12.5, [
        ("1 Mining", "Lithium extraction 2021: Australia %d%%, Chile %d%%, China %d%%" % (F['li_ext_au'], F['li_ext_cl'], F['li_ext_cn'])),
        ("2 Materials", "China: about %d%% of cathode, over %d%% of anode material" % (F['cathode'], F['anode'])),
        ("3 Cells", "China: about %d%% of capacity; CATL %.1f%%, BYD %.1f%% of EV batteries, 2024" % (F['cell'], F['catl24'], F['byd24'])),
        ("4 Packs", "2026 average $%d/kWh, up %d%%; Europe $%d/kWh, down %d%%" % (F['pack26'], F['pack26_chg'], F['eu26'], F['eu26_chg'])),
    ])
    K.kpi_cards(sl, 0.4, 4.5, 12.5, [
        ("%d%%" % F['cell'], "China share of cell capacity", "approximate"),
        ("%d%%" % F['li_prod_cn'], "China share of lithium production", "2021"),
        ("$%d/kWh" % F['pack26'], "Average pack price, up %d%%" % F['pack26_chg'], "BNEF, 1 Dec 2026"),
        ("5", "Exposures to map now", "page 7"),
    ], h=1.4)
    K.sowhat(sl, "So what: the chain is cheap but concentrated, and risk sits in processing and components, so map exposure there now.")


def slide_03(prs, F):
    sl = K.frame(prs, "Ore looks diversified, but China holds %d%% of lithium production and about %d%% or more of cell, cathode and anode capacity" % (F['li_prod_cn'], F['cell']),
                 "Source: %s. Cell, cathode and anode shares are capacity or production estimates; year not stated" % SRC_WIKI, 3, TOTAL)
    sub(sl, "China's share by stage, % (lithium measures are 2021; the rest are capacity or production estimates)")
    K.chart(sl, 0.4, 1.85, 7.6, 4.1,
            ["Lithium extraction", "Lithium production", "Cell capacity (about)", "Cathode material (about)", "Anode material (over)"],
            [("China share", [F['li_ext_cn'], F['li_prod_cn'], F['cell'], F['cathode'], F['anode']])],
            fmt='0"%"', horizontal=True, legend=False,
            point_colors=[K.MG, K.MG, K.ACC, K.ACC, K.ACC])
    K.bullets(sl, 8.3, 1.45, 4.6, 4.5, [
        "Mining is spread: Australia %d%%, Chile %d%%, China %d%% make %d%% of 2021 extraction" % (F['li_ext_au'], F['li_ext_cl'], F['li_ext_cn'], F['li_ext3']),
        "Processing is not: China %d%%, Chile %d%%, Argentina %d%% of 2021 lithium production" % (F['li_prod_cn'], F['li_prod_cl'], F['li_prod_ar']),
        "China also leads refining of graphite, manganese and cobalt; no refining share is given",
        "The bars mix bases and cells sit below cathode and anode, so read a ladder, not a strict step-up",
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: ore sourced outside China still passes through Chinese processing; audit cathode, anode and refining, not mine or cell maker.")


def slide_04(prs, F):
    sl = K.frame(prs, "Quotas and export bans, not mine restarts, are becoming the larger driver of lithium, cobalt and nickel supply",
                 "Source: Crux Investor, Indonesia rejects a broad nickel quota increase (Indonesian energy ministry, 10 July; Bernstein C1 cost estimate)", 4, TOTAL)
    sub(sl, "Policy levers on battery metals and their effect on supply and cost", w=8.2)
    rows = [["Lever", "What has happened", "Effect on buyer"],
            ["Indonesia nickel", "2026 quota not broadly raised; exceptions only for short smelters", "Spot below Bernstein C1 cash cost; firmer if no supply added"],
            ["Zimbabwe lithium", "Lithium export ban", "Supply removed by policy, whatever mines produce"],
            ["DRC cobalt", "Cobalt export quotas", "Availability set by quota, not by restarts"],
            ["Lithium restart", "A delayed restart keeps supply below expected demand", "Stronger lithium prices into 2027"]]
    K.table(sl, 0.4, 1.85, 8.2, [1.7, 3.5, 3.0], rows, rowh=0.8, size=14, hl={1})
    K.bullets(sl, 8.9, 1.45, 4.0, 4.5, [
        "Quota held: stronger nickel, tight lithium into 2027, so input cost rises",
        "Quota loosened or restarts on time: prices ease, policy risk persists",
        "Producers use quotas, licences and processing mandates to capture value",
        "Favour projects in predictable jurisdictions",
    ], size=14, head="Plan on scenarios")
    K.sowhat(sl, "So what: replace extrapolated price and supply assumptions with quota-held and quota-loosened cases for every input.")


def slide_05(prs, F):
    sl = K.frame(prs, "Traceability rules from 2026 make where minerals are mined and processed a question of market access and tax credit",
                 "Source: Crux Investor (EU Battery Regulation); PMC11315894 (US Treasury rules); Pub. L. 117-169; applicability to the company is unconfirmed", 5, TOTAL)
    sub(sl, "Mineral by rule and constraint (as stated in the sources)", w=7.4)
    rows = [["Mineral", "EU 2026 disclosure", "Most limiting", "China leads refining"],
            ["Graphite", "Yes", "Yes", "Yes"],
            ["Cobalt", "Yes", "Yes", "Yes"],
            ["Nickel", "Yes", "Yes", "Not stated"],
            ["Lithium", "Yes", "No", "Not stated"],
            ["Manganese", "Not listed", "Not stated", "Yes"]]
    K.table(sl, 0.4, 1.85, 7.4, [1.7, 1.9, 1.9, 1.9], rows, rowh=0.68, size=14, hl={1, 2})
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "EU: traceability and carbon disclosure for cobalt, lithium, nickel, graphite",
        "US Treasury: document every procurement chain for critical minerals",
        "Traced Qualifying Value Test: does mining and processing value in eligible countries pass the credit threshold",
        "One reading: minerals must be mined in eligible countries, wherever processed",
    ], size=14, head="What the rules require")
    K.sowhat(sl, "So what: the hardest minerals to replace are hardest to certify; test credit eligibility before committing volumes.")


def slide_06(prs, F):
    sl = K.frame(prs, "LFP supports %d million EVs on constrained minerals, %.1f times NCA, but new chemistries will not scale before 2027" % (round(F['lfp']), F['lfp_x']),
                 "Source: PMC11315894 (mineral bottleneck study); PNNL ESGC cost report, Dec 2020; BNEF, 1 Dec 2026; Troy Technical, 18 Oct 2026; CATL (Wikipedia)", 6, TOTAL)
    sub(sl, "EVs supported under constrained mineral supply, millions, by chemistry (study scenario)", w=6.9)
    K.chart(sl, 0.4, 1.85, 6.9, 4.1, ["LFP", "NCA", "NMC 811", "NMC 523", "NMC 622"],
            [("EVs supported (million)", [F['lfp'], F['nca'], F['nmc811'], F['nmc523'], F['nmc622']])],
            fmt='0.00', legend=False, point_colors=[K.ACC, K.MG, K.MG, K.MG, K.MG])
    K.bullets(sl, 7.6, 1.45, 5.3, 4.5, [
        "LFP needs more passive material per Wh because of lower Ah and Wh capacity",
        "Sodium-ion is commercial in 2026 at a premium to LFP: $%d/kWh cells in China against $%d/kWh LFP cell average (scopes differ)" % (F['na_cell'], F['lfp_cell']),
        "All-solid-state mass production has moved to 2027 and beyond; shipments are semi-solid only",
        "Cell-to-pack lifts pack density from %s to %d Wh/kg (CATL), a design gain, not a mineral one" % (F['ctp_lo'], F['ctp_hi']),
    ], size=14, head="Why chemistry is a hedge, not a fix")
    K.sowhat(sl, "So what: pilot LFP and sodium-ion as hedges; do not stake asset lives on solid-state timing.")


def slide_07(prs, F):
    sl = K.frame(prs, "Five exposures matter to a buyer: processing stage, policy shocks, traceability, chemistry and cell-supplier concentration",
                 "Source: Wikipedia (concentration); Crux Investor (policy); PMC11315894; Troy Technical, 18 Oct 2026; EVE Energy (Wikipedia), 2024 shares; BNEF, 9 Dec 2025", 7, TOTAL)
    rows = [["Exposure", "Evidence", "Action for leadership"],
            ["1 Processing stage", "China: anode over %d%%, cathode about %d%%, cells about %d%%" % (F['anode'], F['cathode'], F['cell']), "Map suppliers to cathode, anode, refining"],
            ["2 Policy shocks", "Flat nickel quota; Zimbabwe lithium ban; DRC cobalt quotas", "Run quota-held and loosened cost cases"],
            ["3 Eligibility", "EU 2026 disclosure; US traced value test", "Audit traceability before committing volumes"],
            ["4 Chemistry timing", "Sodium-ion above LFP; solid-state 2027 and beyond", "Pilot as hedges; no solid-state bets"],
            ["5 Cell suppliers", "CATL %.1f%% + BYD %.1f%% = %.1f%% of EV batteries, 2024" % (F['catl24'], F['byd24'], F['top2']), "Set a cap on volume with the two"]]
    K.table(sl, 0.4, 1.45, 12.5, [2.6, 5.4, 4.5], rows, rowh=0.76, size=14, hl={1})
    K.sowhat(sl, "So what: size any hedge from non-China quotes, not the $%d/kWh gap (China $%d vs global $%d, 2025); owners and dates to be set at this meeting." % (F['gap'], F['pack_cn25'], F['pack25']))


for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    pass

prs = K.new_prs()
for fn in (slide_01, slide_02, slide_03, slide_04, slide_05, slide_06, slide_07):
    fn(prs, F)
K.lint(prs)
prs.save(os.environ['DECK_OUT'])