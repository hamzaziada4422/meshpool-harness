import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    """Cover page: the answer up front, with the three facts that carry it."""
    sl = K.cover(
        prs,
        "Partner-led events top the portfolio, but the 40-50 band mixes formats, so test external draw in 2027",
        "MADS events review 2026 | Mathematics, Actuarial and Data Science Association | December 2026",
        footer="Source: MADS events report 2026 (Report1_reconstructed.docx), attendance as reported; figures marked + are lower bounds",
        sections=[
            ("Finomics 200+ and Mathematics of Music 93 top the year, both partner-hosted", "the two highest-attendance events of 2026"),
            ("The 40-50 band mixes partner-hosted and MADS-run events", "Alumni Dinner 50 and SOA final 40 against Curve Stitching 50, GAP 40 and Orientation 40"),
            ("The bottom four events, all MADS-run socials, drew 15-35", "Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15"),
        ],
    )
    return sl

def slide_02(prs, F):
    sl = K.frame(prs,
                 "Run a pre-registered 2027 test of partner-led formats, cap repeat socials at one edition and fund larger rooms",
                 "Source: MADS events report 2026, event table (attendance as reported; Finomics 200+ is a lower bound)",
                 2, 8)

    # ---- figures, straight from the report table ----
    finomics, music, talk2, talk1, alumni = 200, 93, 70, 60, 50
    curve, gap, orient = 50, 40, 40
    bgn1, bgn2 = 35, 15
    drop = bgn1 - bgn2                      # 20
    drop_pct = drop / bgn1                  # 57%

    # ---- three decisions, one card each ----
    cards = [
        ("1", "Approve a partner-led event programme for 2027",
         "Every event above 50 attendees had an outside partner or speaker: Finomics 200+, "
         "Mathematics of Music 93, Industry Talk #2 70, Industry Talk #1 60, Alumni Dinner 50. "
         "Run the 40-50 band as a pre-registered test, since it mixes partner-hosted "
         "(Alumni Dinner 50, SOA final 40) with MADS-run (Curve Stitching 50, GAP 40, Orientation 40)."),
        ("2", "Cap repeat socials at one edition",
         "Board Game Night fell from 35 to 15 between editions, a drop of 20 attendees or 57% of the "
         "first edition. With n=2 and no dates, timing or venue control, treat this as a signal to "
         "monitor: if a second edition runs, pre-register the hypothesis and collect the dates."),
        ("3", "Fund larger rooms for the two capped workshops",
         "Curve Stitching drew 50 against a room cap of 50 and GAP drew 40 against a cap of 40, so both "
         "recorded figures are floors, not demand. The uncapped MADS-run socials drew 35, 25, 20 and 15, "
         "so the marginal attendee is more likely available at the workshops."),
    ]

    x, y, w, h, gap_in = 0.5, 1.6, 12.33, 1.42, 0.3
    for i, (num, head, body) in enumerate(cards):
        top = y + i * (h + gap_in)
        K.rect(sl, x, top, w, h, K.LG)
        K.badge(sl, x + 0.18, top + 0.22, 0.5, num)
        K.tb(sl, x + 0.9, top + 0.12, w - 1.1, 0.34, head, size=15, bold=True, color=K.NAVY)
        K.tb(sl, x + 0.9, top + 0.5, w - 1.1, h - 0.6, body, size=12, color=K.NAVY)

    K.sowhat(sl, "So what: approve the partner-led programme and the room funding now, and run the "
                 "40-50 band and any repeat social as pre-registered 2027 tests, not as proven formats.")

def slide_03(prs, F):
    sl = K.frame(prs, "Partner- or speaker-led events top the portfolio, but the 40-50 band mixes MADS-run and partner-hosted events",
                 "Source: MADS events report 2026, attendance as reported; Finomics 200+ is a lower bound", 3, 8)

    # ---- exhibit: ranked attendance, three bands, accent on the mixed 40-50 band ----
    x, y, w, h = 0.5, 1.6, 7.6, 4.85
    K.tb(sl, x, y - 0.28, w, 0.25, ["Attendees by event, 2026 (number of attendees; Finomics 200+ is a floor)"],
         size=11, color=K.GREY)

    events = [
        ("Finomics", 200, "top"), ("Mathematics of Music", 93, "top"),
        ("Research Competition sign-ups", 85, "top"), ("Industry Talk #2", 70, "top"),
        ("Industry Talk #1", 60, "top"), ("Curve Stitching Workshop", 50, "mid"),
        ("Alumni Dinner", 50, "mid"), ("Actuarial Case Competition finals", 40, "mid"),
        ("GAP Workshop", 40, "mid"), ("MADS Orientation", 40, "mid"),
        ("Board Game Night #1", 35, "low"), ("CineMADS", 25, "low"),
        ("MADS Study Cafe", 20, "low"), ("Board Game Night #2", 15, "low"),
    ]
    n = len(events)
    row_h = h / n
    maxv = 200.0
    bar_x = x + 2.55
    bar_w = w - 2.55 - 0.55
    for i, (name, val, band) in enumerate(events):
        yy = y + i * row_h
        K.tb(sl, x, yy, 2.5, row_h, [name], size=10, color=K.NAVY, anchor="middle")
        bw = max(0.02, bar_w * val / maxv)
        fill = K.ACC if band == "mid" else (K.NAVY if band == "top" else K.MG)
        K.rect(sl, bar_x, yy + row_h * 0.18, bw, row_h * 0.64, fill)
        lbl = "200+" if name == "Finomics" else str(val)
        K.tb(sl, bar_x + bw + 0.05, yy, 0.5, row_h, [lbl], size=10,
             color=K.ACC if band == "mid" else K.NAVY, bold=(band == "mid"), anchor="middle")

    # band markers
    K.tb(sl, x, y + 5 * row_h - 0.02, 2.5, 0.2, ["40-50 band"], size=10, color=K.ACC, bold=True)
    K.tb(sl, x, y + 10 * row_h - 0.02, 2.5, 0.2, ["MADS-run socials"], size=10, color=K.GREY, bold=True)

    # ---- evidence column ----
    bx, bw2 = 8.4, 4.43
    K.bullets(sl, bx, 1.6, bw2, 4.85, [
        "Top five: Finomics 200+ (partner-hosted), Mathematics of Music 93 (School of Music), Research Competition sign-ups 85, Industry Talk #2 70 (outside speaker), Industry Talk #1 60",
        "40-50 band holds five events: Curve Stitching 50 and GAP 40 (MADS-run, both full at room cap), Alumni Dinner 50 and Actuarial Case Competition finals 40 (partner-hosted), MADS Orientation 40 (MADS-run)",
        "Bottom four are all MADS-run socials: Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15",
        "The 40-50 band mixes 2 partner-hosted with 3 MADS-run events, so external draw is a hypothesis to test, not a proven driver",
    ], size=12, head="What the ranking shows")

    K.sowhat(sl, "So what: the top of the portfolio is partner- or speaker-led, but the 40-50 band mixes formats, so run the 2027 comparison before cutting any MADS-run format.")

def slide_04(prs, F):
    # ---- figures (literals from the report; arithmetic done here) ----
    finomics, music, alumni, soa_final = 200, 93, 50, 40   # F6, F7, F12, F13
    curve, gap = 50, 40                                     # F11, F14
    bgn1, cine, cafe, bgn2 = 35, 25, 20, 15                 # F16, F17, F18, F19
    partner_vals = [finomics, music, alumni, soa_final]
    partner_avg = sum(partner_vals) / len(partner_vals)     # 383/4 = 95.75
    workshop_avg = (curve + gap) / 2                        # 90/2 = 45
    social_vals = [bgn1, cine, cafe, bgn2]
    social_avg = sum(social_vals) / len(social_vals)        # 95/4 = 23.75
    drop = bgn1 - bgn2                                      # 20
    drop_pct = drop / bgn1 * 100                            # 57.1%

    sl = K.frame(prs,
                 "Partner-hosted events average 96 attendees against 24 for MADS-run socials, a 4x gap that "
                 "justifies testing external draw in 2027",
                 "Source: MADS events report 2026, attendance table; averages computed from the four partner-hosted "
                 "events with data (Finomics 200+ is a floor) and the four MADS-run socials",
                 4, 8)

    # ---- exhibit: average attendance by format group (horizontal bars) ----
    K.chart(sl, 0.5, 1.55, 7.6, 3.9,
            ["Partner-hosted\n(n=4 with data)", "MADS-run\nworkshops (n=2)", "MADS-run\nsocials (n=4)"],
            [("Average attendance", [partner_avg, workshop_avg, social_avg])],
            colors=[K.ACC, K.GREY, K.GREY],
            fmt='0',
            horizontal=True,
            labels=True)

    K.tb(sl, 0.5, 5.55, 7.6, 0.3,
         "Average attendees per event, 2026; Finomics 200+ counted as 200, so the partner-hosted average is a floor",
         size=10, color=K.GREY)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.35, 1.55, 4.48, 3.9, [
        "Partner-hosted average 96 on the four with data: Finomics 200+, Mathematics of Music 93, Alumni Dinner 50, "
        "Actuarial Case Competition finals 40 (383/4 = 95.75)",
        "MADS-run workshops average 45: Curve Stitching 50 and GAP 40, both full at room cap, so 45 is a floor too",
        "MADS-run socials average 24: Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15 "
        "(95/4 = 23.75)",
        "Board Game Night fell from 35 to 15 between editions, a drop of 20 or 57%, a signal to monitor rather than a "
        "proven format failure (n=2, no dates or venue control)",
    ], size=13, head="What the averages say")

    K.sowhat(sl, "So what: the 4x gap is directional, not causal, so run the 2027 partner-led test rather than "
                 "cutting MADS-run formats that sit in the same 40-50 band.")

def slide_05(prs, F):
    sl = K.frame(prs, "Curve Stitching (50) and GAP (40) were full at room cap, so recorded attendance is a floor",
                 "Source: MADS events report 2026, event table (Curve Stitching, GAP, Board Game Night #1 and #2, CineMADS, Study Cafe); averages computed from those figures",
                 5, 8)

    # ---- figures (literals from the facts; arithmetic done here) ----
    curve, curve_cap = 50, 50
    gap, gap_cap = 40, 40
    socials = [("Board Game Night #1", 35), ("CineMADS", 25), ("Study Cafe", 20), ("Board Game Night #2", 15)]
    ws_avg = (curve + gap) / 2                            # 45
    soc_avg = sum(v for _, v in socials) / len(socials)   # 24
    ws_total = curve + gap                                # 90
    soc_total = sum(v for _, v in socials)                # 95

    # ---- exhibit: capped workshops against uncapped socials, cap marked ----
    cats = ["Curve Stitching", "GAP Workshop", "Board Game Night #1", "CineMADS", "Study Cafe", "Board Game Night #2"]
    vals = [curve, gap, 35, 25, 20, 15]
    K.chart(sl, 0.5, 1.95, 7.6, 4.5, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.GREY, K.GREY, K.GREY, K.GREY],
            fmt='0', legend=False, labels=True)
    K.tb(sl, 0.5, 1.6, 7.6, 0.32,
         ["Attendees, 2026. Curve Stitching and GAP were full at a room cap of 50 and 40; the four socials had no cap."],
         size=10, color=K.GREY)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.6, 4.43, 4.85, [
        "Curve Stitching drew 50 against a room cap of 50, so 50 is a ceiling, not a demand reading",
        "GAP drew 40 against a room cap of 40, the same ceiling effect",
        "The four MADS-run socials had no cap and still drew 35, 25, 20 and 15, so those are demand figures",
        "MADS-run workshops average 45 (50 and 40) against 24 for MADS-run socials (35, 25, 20, 15)",
        "The two capped workshops recorded 90 between them; the four uncapped socials recorded 95 in total",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: fund larger rooms for Curve Stitching and GAP before adding socials, because the marginal attendee is available at the capped workshops, not at the uncapped socials.")

def slide_06(prs, F):
    # ---- figures (literals from the facts; arithmetic done here) ----
    rec_events = 14          # events with recorded attendance (Finomics .. Board Game Night #2)
    internal_only = 12       # internal newsletter only among those 14
    external_rec = 2         # external coverage among those 14 (Actuarial Case Comp finals, SOA-hosted)
    partner_run_unrec = 2    # SOA Regional Symposium, Beltone AI Hackathon: partner-run, attendance not recorded
    pct_internal = round(100 * internal_only / rec_events)   # 86%
    pct_external = 100 - pct_internal                        # 14%

    sl = K.frame(prs,
                 "Of 14 events with recorded attendance, 12 were internal newsletter only; the 2 external-coverage events were partner-hosted",
                 "Source: MADS events report 2026, media coverage column (Finomics to Board Game Night #2); SOA Regional Symposium and Beltone AI Hackathon rows",
                 6, 8)

    # ---- exhibit: coverage split of the 14 events with recorded attendance ----
    K.tb(sl, 0.5, 1.45, 7.6, 0.3,
         ["Media coverage of the 14 events with recorded attendance, number of events"],
         size=12, color=K.GREY)
    K.chart(sl, 0.5, 1.78, 7.6, 3.0,
            ["Internal newsletter only", "External coverage"],
            [("Events", [internal_only, external_rec])],
            colors=[K.ACC, K.NAVY], fmt='0',
            labels=True, legend=False)
    K.tb(sl, 0.5, 4.85, 7.6, 0.3,
         ["12 of 14 = 86% internal only; 2 of 14 = 14% external, both partner-hosted (SOA final, SOA Symposium)"],
         size=11, color=K.GREY)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.45, 4.43, 4.5, [
        "12 of the 14 events with recorded attendance were internal newsletter only (86%)",
        "The only external coverage among those 14 is the Actuarial Case Competition finals, hosted with the SOA (40 attendees)",
        "The SOA Regional Symposium and Beltone AI Hackathon also drew external coverage, but both are partner-run with MADS supporting",
        "Attendance was not recorded for those two partner-run events, so their reach cannot be sized or ranked",
    ], size=13, head="What the coverage column shows")

    K.sowhat(sl, "So what: MADS' own flagship moments (Finomics, Mathematics of Music) stayed internal, so make external coverage a partner deliverable and a condition of support, not an expectation.")

def slide_07(prs, F):
    sl = K.frame(prs, "Run a controlled 2027 test of partner-led formats, cap repeat socials and fund larger rooms",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx), event table; counts and averages computed from the reported attendance figures", 7, 8)

    # ---- figures, copied from the facts (no F reads) ----
    finomics, music = 200, 93          # F6, F7 (Finomics is a 200+ lower bound)
    bgn1, bgn2 = 35, 15                # F16, F19
    curve, gap = 50, 40                # F11, F14
    recorded, internal = 14, 12        # events with recorded attendance; internal-newsletter-only

    # ---- exhibit: the 2027 test design, one row per decision, with the evidence it rests on ----
    rows = [
        ["Decision for 2027", "What changes", "Evidence it rests on"],
        ["Test partner-led formats", "Run the 40-50 band as a controlled comparison, same format with and without a partner",
         "The 40-50 band mixes partner-hosted (Alumni Dinner 50, SOA final 40) with MADS-run (Curve Stitching 50, GAP 40, Orientation 40)"],
        ["Cap repeat socials at one edition", "No second edition of a social format until dates and timing are recorded",
         "Board Game Night fell from 35 to 15 between editions, a drop of 20 or 57%"],
        ["Fund larger rooms for the capped workshops", "Add capacity where demand is capped, not where it is absent",
         "Curve Stitching 50 and GAP 40 were both full at room cap; uncapped socials drew 35, 25, 20 and 15"],
        ["Make reporting a condition of partner support", "Attendance and external coverage written into every partner agreement",
         "12 of 14 events with recorded attendance stayed internal newsletter only"],
        ["Collect attendance for the two partner-run events", "Record a number for the SOA Regional Symposium and Beltone AI Hackathon",
         "Both are listed as attendance not recorded, so their reach cannot be sized"],
    ]
    K.table(sl, 0.5, 1.5, 12.33, [3.0, 4.4, 4.93], rows, rowh=0.72, size=11,
            hl={1, 2, 3}, align_right_from=None)

    # ---- supporting evidence below the exhibit ----
    K.bullets(sl, 0.5, 5.5, 12.33, 1.0, [
        "The test is controlled, not a bet: the 40-50 band mixes partner-hosted (Alumni Dinner 50, SOA final 40) with MADS-run (Curve Stitching 50, GAP 40, Orientation 40), so external draw is a hypothesis to test, not a proven driver",
        "Two of the five decisions need no new money: the social cap and the reporting condition are policy changes; only the larger rooms carry a cost, and the amount is not in the report",
    ], size=12, head=None)

    K.sowhat(sl, "So what: approve the five decisions today; the partner-led test, the social cap and the room funding are the three that change 2027 attendance, and the reporting condition is what lets the department size the next round.")

def slide_08(prs, F):
    # ---- figures (literals from the facts; arithmetic shown on the page) ----
    finomics, music, alumni, soa_final = 200, 93, 50, 40          # F6, F7, F12, F13
    curve, gap = 50, 40                                            # F11, F14
    bgn1, bgn2 = 35, 15                                            # F16, F19
    recorded = 14                                                  # F6-F19
    internal = 12                                                  # F6-F19
    partner_avg = (finomics + music + alumni + soa_final) / 4      # = 95.75
    social_avg = (bgn1 + 25 + 20 + bgn2) / 4                       # = 23.75
    drop = bgn1 - bgn2                                             # = 20

    sl = K.frame(prs,
                 "Approve the 2027 partner-led test, the social cap and the room funding today",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx), event table; averages computed from the "
                 "reported figures: partner-hosted (200+93+50+40)/4 = 95.75, MADS-run socials (35+25+20+15)/4 = 23.75.",
                 8, 8)

    # ---- the ask, stated once, in one line ----
    K.tb(sl, 0.5, 1.42, 12.33, 0.42,
         [[("The motion: ", True, K.NAVY),
           ("approve the 2027 partner-led event programme, cap repeat socials at one edition, and fund larger rooms "
            "for the two capped workshops.", False, K.NAVY)]],
         size=14, anchor='l')

    # ---- five decisions, each with its number and its owner ----
    rows = [
        ["Decision", "What it rests on", "Owner", "Timing"],
        ["1. Approve the partner-led event programme for 2027, with the 40-50 band run as a controlled test",
         "Partner-hosted events average 95.75 attendees (n=4: 200+, 93, 50, 40) against 23.75 for MADS-run socials (n=4)",
         "President", "Q1 2027"],
        ["2. Cap repeat socials at one edition",
         "Board Game Night fell from 35 to 15 between editions, a drop of 20 (57% of the first edition)",
         "VP Events", "Q1 2027"],
        ["3. Fund larger rooms for Curve Stitching and GAP",
         "Both were full at room cap, 50 of 50 and 40 of 40, so recorded attendance is a floor",
         "Treasurer", "Q2 2027"],
        ["4. Make attendance reporting and external coverage a condition of partner support",
         "12 of the 14 events with recorded attendance were internal newsletter only",
         "President", "Q2 2027"],
        ["5. Collect attendance for the SOA Regional Symposium and the Beltone AI Hackathon",
         "Both are partner-run with attendance not recorded, so their reach cannot be sized",
         "VP Events", "Q2 2027"],
    ]
    K.table(sl, 0.5, 1.95, 12.33, [3.1, 5.6, 1.6, 2.03], rows, rowh=0.62, size=12,
            fmt={(0, c): dict(fill=K.NAVY, bold=True, color=K.WHITE) for c in range(4)},
            align_right_from=None)

    # ---- what the decision does not yet rest on ----
    K.tb(sl, 0.5, 5.62, 12.33, 0.55,
         [[("Not yet sized: ", True, K.ACC),
           ("the 2027 test budget, the number of repeat social editions allowed and the larger-room funding amount "
            "are not in the 2026 report; the department should set them when it approves the programme, and the "
            "40-50 band test should be pre-registered so the result is readable.", False, K.NAVY)]],
         size=11, anchor='t')

    K.sowhat(sl, "So what: approve the three decisions today, and the 2027 test will show whether external draw, "
                 "not the format, is what fills the room.")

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
