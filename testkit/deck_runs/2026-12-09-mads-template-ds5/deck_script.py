import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # Cover page. Title carries the answer; subtitle, date and the four proof points only.
    # Averages computed from the report's own attendance figures:
    #   externally-drawn: (200 + 93 + 85 + 70) / 4 = 112
    #   routine MADS-run: (60 + 40 + 40 + 35 + 25 + 20 + 15) / 7 = 33.6 -> 33
    ext = (200 + 93 + 85 + 70) / 4
    routine = (60 + 40 + 40 + 35 + 25 + 20 + 15) / 7
    title = ("MADS 2026: externally-drawn formats averaged %d attendees, routine "
             "MADS-run events %d, so shift four events and fix measurement"
             % (round(ext), round(routine)))
    K.cover(
        prs,
        title,
        "Mathematics, Actuarial and Data Science Association: 2026 year in review "
        "and 2027 format recommendations",
        footer="December 2026",
        sections=[
            "Externally-drawn formats averaged %d attendees (Finomics 200+, Mathematics of Music 93, "
            "Research Competition 85, Industry Talk #2 70)" % round(ext),
            "Routine MADS-run events averaged %d attendees (Industry Talk #1 60, Orientation 40, "
            "Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15)" % round(routine),
            "Both capped workshops filled their rooms (Curve Stitching 50/50, GAP 40/40), so their "
            "attendance is a ceiling, not a demand signal",
            "14 of 16 events got internal newsletter coverage only; the two external hits are partner-run",
        ],
    )

def slide_02(prs, F):
    # ---- figures: literals from the MADS events report 2026, arithmetic done here ----
    finomics, music, research, talk2, talk1 = 200, 93, 85, 70, 60
    orient, bgn1, cine, cafe, bgn2 = 40, 35, 25, 20, 15
    ext_avg = (finomics + music + research + talk2) / 4.0             # 112.0
    routine_avg = (talk1 + orient + bgn1 + cine + cafe + bgn2) / 6.0  # 33.3
    bgn_drop = (bgn1 - bgn2) / float(bgn1)                            # 0.571

    sl = K.frame(prs,
                 "Externally-drawn formats averaged 112 attendees against 33 for routine MADS-run events, so shift four events and fix measurement",
                 "Source: MADS events report 2026, attendance table (16 events). Averages computed here: (200+93+85+70)/4 = 112; (60+40+35+25+20+15)/6 = 33.3",
                 2, 8)

    # ---- exhibit: the two families, the deciding numbers, labelled ----
    K.tb(sl, 0.5, 1.45, 6.6, 0.3,
         ["Average attendees per event, 2026 (events in each family in brackets)"],
         size=11, color=K.NAVY, bold=True)
    K.chart(sl, 0.5, 1.8, 6.6, 2.6,
            ["Externally-drawn (4)", "Routine MADS-run (6)"],
            [("Average attendees", [ext_avg, routine_avg])],
            colors=[K.ACC, K.GREY], fmt='0',
            labels=True, legend=False)
    K.tb(sl, 0.5, 4.45, 6.6, 0.75,
         ["Externally-drawn = Finomics 200+, Mathematics of Music 93, Research Competition 85, Industry Talk #2 70. "
          "Routine MADS-run = Industry Talk #1 60, Orientation 40, Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15."],
         size=10, color=K.GREY)

    # ---- supporting evidence, right column ----
    K.bullets(sl, 7.35, 1.45, 5.48, 3.3, [
        "The gap is 79 attendees per event (112 against 33), so format choice, not student demand, sets the room",
        "The two capped workshops are excluded from both families: Curve Stitching 50/50 and GAP 40/40 were full, so their attendance is a ceiling, not a demand reading",
        "Board Game Night fell 57% from 35 to 15 on the same format, the clearest sign that repeat social editions lose draw",
        "14 of 16 events got internal newsletter coverage only; the two externally covered events (SOA, Beltone) are partner-run, so MADS' own reach is unproven",
        "The SOA Regional Symposium and Beltone AI Hackathon have no recorded attendance, so MADS cannot show what its support produced",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: shift four events into externally-drawn formats and require attendance recording from partners; the four-event shift is a planning judgement, not a figure the report gives.")

def slide_03(prs, F):
    sl = K.frame(prs,
        "Top four by attendance: Finomics 200+, Mathematics of Music 93, Research Competition 85, Industry Talk #2 70 - "
        "external draw, not partner status, is the driver",
        "Source: MADS events report 2026, attendance as reported; Finomics marked + (lower bound). "
        "Research Competition is sign-ups only, submissions not yet counted.",
        3, 8)

    cats = ["Finomics", "Math of Music", "Research Comp.", "Industry Talk #2", "Industry Talk #1",
            "Alumni Dinner", "Actuarial Case Comp.", "Orientation", "Board Game Night #1",
            "CineMADS", "Study Cafe", "Board Game Night #2"]
    vals = [200, 93, 85, 70, 60, 50, 40, 40, 35, 25, 20, 15]
    pcols = [K.ACC, K.ACC, K.ACC, K.ACC] + [K.MG] * 8

    K.chart(sl, 0.5, 1.5, 7.6, 4.5, cats, [("Attendees", vals)],
            colors=[K.ACC], fmt='0', horizontal=True, labels=True, point_colors=pcols)

    K.tb(sl, 8.35, 1.5, 4.45, 0.3,
         ["Attendance by event, 2026 (attendees)"], size=12, color=K.NAVY, bold=True)

    K.bullets(sl, 8.35, 1.9, 4.45, 3.7, [
        "The top four are not all partner-hosted: Research Competition (85) is MADS-run and Industry Talk #2 (70) is an outside-speaker event",
        "Finomics 200+ is a lower bound, so its gap to Mathematics of Music (93) is at least 107 attendees",
        "The four externally-drawn formats average 112 attendees (200+93+85+70)/4 against 33 for the six routine MADS-run events (60+40+40+35+25+20+15)/6",
        "Partner status alone does not explain the ranking: Alumni Dinner (50, partner-hosted) sits below Industry Talk #1 (60, MADS-run)",
        "The four highlighted events are the only ones above 60; the next eight fall in a 15 to 60 band",
    ], size=12, head="What the ranking shows")

    K.sowhat(sl, "So what: resource formats with an external draw - flagship, cross-disciplinary, competition and outside speaker - "
                 "rather than assuming only partner-hosted events fill a room.")

def slide_04(prs, F):
    # ---- figures: literals from the facts, arithmetic shown on the page ----
    ext = [("Finomics", 200), ("Mathematics of Music", 93), ("Research Competition", 85),
           ("Industry Talk #2", 70), ("Industry Talk #1", 60)]
    cap = [("Curve Stitching", 50), ("GAP Workshop", 40)]
    rou = [("Orientation", 40), ("Board Game Night #1", 35), ("CineMADS", 25),
           ("Study Cafe", 20), ("Board Game Night #2", 15)]
    ext_avg = sum(v for _, v in ext) / len(ext)   # 508 / 5 = 101.6
    cap_avg = sum(v for _, v in cap) / len(cap)   # 90 / 2 = 45.0
    rou_avg = sum(v for _, v in rou) / len(rou)   # 135 / 5 = 27.0

    sl = K.frame(prs,
                 "Three format families, three patterns: externally-drawn events average 102, capped workshops hit their ceiling, and routine MADS-run events average 27",
                 "Source: MADS events report 2026, attendance table; averages computed from the listed attendees (Finomics 200+ is a lower bound)",
                 4, 8)

    # ---- exhibit: one column per format family, values labelled ----
    K.tb(sl, 0.5, 1.40, 7.6, 0.3,
         [("Average attendance by format family (attendees per event)", True, K.NAVY)], size=12)
    K.chart(sl, 0.5, 1.74, 7.6, 3.30,
            ["Externally-drawn\n(5 events)", "Capped workshops\n(2 events)", "Routine MADS-run\n(5 events)"],
            [("Average attendees", [ext_avg, cap_avg, rou_avg])],
            colors=[K.ACC, K.MG, K.GREY], fmt='0.0', labels=True, legend=False)
    K.tb(sl, 0.5, 5.12, 7.6, 0.75,
         [("Externally-drawn average = (200+93+85+70+60) / 5 = 101.6", False, K.MG),
          ("Capped = (50+40) / 2 = 45.0; routine = (40+35+25+20+15) / 5 = 27.0", False, K.MG)], size=10)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.35, 1.40, 4.48, 4.55, [
        "Externally-drawn: Finomics 200+, Mathematics of Music 93, Research Competition 85, Industry Talk #2 70, Industry Talk #1 60, average 102",
        "Capped workshops: Curve Stitching 50 of 50 and GAP 40 of 40, both full, average 45, a room ceiling not a demand signal",
        "Routine MADS-run: Orientation 40, Board Game Night #1 35, CineMADS 25, Study Cafe 20, Board Game Night #2 15, average 27",
        "The three families do not overlap: every event sits in exactly one, so the pattern is a format effect, not a partner effect",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: grow the externally-drawn family, test a larger room for the two capped workshops, and stop adding repeat social editions.")

def slide_05(prs, F):
    # Page 5 of 8: capped workshops are a ceiling, not a demand signal.
    # One exhibit: a capacity-vs-attendance table (no chart, no repeat of page 4's family chart).
    sl = K.frame(prs,
                 "Both capped workshops hit 100% room fill (50/50, 40/40), so their attendance is a ceiling, not a demand signal",
                 "Source: MADS events report 2026, event table. Fill rate = attendees / room cap: Curve Stitching 50/50, GAP 40/40, Study Cafe 20 with no cap.",
                 5, 8)

    # ---- exhibit: capacity vs attendance, capped rooms against the uncapped comparator ----
    K.tb(sl, 0.5, 1.45, 7.6, 0.3,
         ["Room capacity against attendance, capped workshops and the uncapped comparator"],
         size=12, color=K.GREY, bold=True)

    rows = [
        ["Event", "Attendees", "Room cap", "Fill rate", "Reading"],
        ["Curve Stitching Workshop", "50", "50 (full)", "100%", "Ceiling"],
        ["GAP Workshop", "40", "40 (full)", "100%", "Ceiling"],
        ["MADS Study Cafe", "20", "no cap", "n/a", "Free demand"],
    ]
    K.table(sl, 0.5, 1.8, 7.6, [2.5, 1.1, 1.3, 1.0, 1.7], rows,
            rowh=0.55, size=13,
            fmt={(1, 3): dict(bold=True, color=K.ACC),
                 (2, 3): dict(bold=True, color=K.ACC),
                 (1, 4): dict(bold=True, color=K.ACC),
                 (2, 4): dict(bold=True, color=K.ACC)},
            align_right_from=1)

    K.tb(sl, 0.5, 4.35, 7.6, 1.5,
         [[("Both capped rooms were full: 50 of 50 and 40 of 40, a 100% fill rate. ", False, K.NAVY),
           ("The Study Cafe, with no cap, drew 20, so 20 is the only free-demand reading among the workshop-type events. ", False, K.NAVY),
           ("A full capped room measures the room, not the demand: the report does not record how many students were turned away.", True, K.ACC)]],
         size=13)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.45, 4.43, 4.5, [
        "Curve Stitching Workshop: 50 attendees in a room capped at 50 and full, so fill rate is 50/50 = 100%",
        "GAP Workshop: 40 attendees in a room capped at 40 and full, so fill rate is 40/40 = 100%",
        "MADS Study Cafe: 20 attendees with no cap, the only uncapped workshop-type event, so 20 is a free-demand reading",
        "The report does not record how many students were turned away, so the size of the unmet demand is unknown",
        "Test for 2027: a larger room moving Curve Stitching above 50 or GAP above 40 confirms the format scales; flat at 50 and 40 means the cap was the demand",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: do not read 50 and 40 as demand. Test a larger room for both workshops in 2027 before cutting or scaling them.")

def slide_06(prs, F):
    # ---- facts (literals from the report) ----
    bgn1 = 35          # Board Game Night #1 attendees
    bgn2 = 15          # Board Game Night #2 attendees, same format
    drop = bgn1 - bgn2 # 20
    pct = drop / bgn1  # 0.5714 -> 57%
    cine = 25          # CineMADS
    cafe = 20          # MADS Study Cafe, no cap
    orient = 40        # MADS Orientation
    routine_avg = (60 + orient + bgn1 + cine + cafe + bgn2) / 6  # 32.5 -> 33

    sl = K.frame(prs,
                 "Repeat social formats decay: Board Game Night fell 57% from 35 to 15 with the same format",
                 "Source: MADS events report 2026, event table. Drop = 35 - 15 = 20 attendees; 20 / 35 = 57%. Routine MADS-run average = (60 + 40 + 35 + 25 + 20 + 15) / 6 = 33.",
                 6, 8)

    # ---- exhibit: the two editions of the same format, first vs second ----
    K.chart(sl, 0.5, 1.6, 7.6, 4.85,
            ["Board Game Night #1", "Board Game Night #2"],
            [("Attendees", [bgn1, bgn2])],
            colors=[K.ACC, K.GREY],
            fmt='0',
            labels=True)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.6, 4.43, 4.85, [
        "Board Game Night #1 drew 35 attendees; the second edition, run on the same format, drew 15",
        "That is a fall of 20 attendees, or 57% of the first edition's attendance",
        "The two editions are described as the same format, so the drop is not explained by a format change",
        "The other repeatable social formats sit at the same low level: CineMADS 25 and Study Cafe 20, against 40 at Orientation",
        "Routine MADS-run events average 33 attendees (60, 40, 35, 25, 20, 15 across six events)",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: do not fund a third Board Game Night on the current model; consolidate social formats into fewer, larger events or give them a new hook.")

    return sl

def slide_07(prs, F):
    # ---- figures (literals from the facts; no F keys) -------------------
    total_events = 16
    internal_only = 14
    external_cov = 2
    mads_run = 14          # 16 events less the 2 partner-run supported events
    mads_run_external = 0  # no MADS-run event is listed with external coverage
    soa_att = 40           # Actuarial Case Competition finals, partner-hosted (SOA)

    sl = K.frame(prs,
                 "MADS' external visibility is borrowed: both externally covered events are partner-run",
                 "Source: MADS events report 2026, event table (16 events listed); attendance as reported, figures marked + are lower bounds",
                 7, 8)

    # ---- exhibit: coverage split, 16 events -----------------------------
    K.tb(sl, 0.5, 1.45, 7.6, 0.3,
         ["Media coverage by event, 2026 (events)"], size=12, color=K.NAVY, bold=True)
    K.chart(sl, 0.5, 1.8, 7.6, 2.6,
            ["Internal newsletter only", "External coverage"],
            [("Events", [internal_only, external_cov])],
            colors=[K.ACC, K.NAVY], fmt='0', legend=False, labels=True)
    K.tb(sl, 0.5, 4.5, 7.6, 0.3,
         ["16 events listed; 14 internal only, 2 external (both partner-run)"],
         size=11, color=K.GREY)

    # ---- who holds the two external hits --------------------------------
    K.tb(sl, 0.5, 4.9, 7.6, 0.3,
         ["The two externally covered events, and who ran them"], size=12, color=K.NAVY, bold=True)
    K.table(sl, 0.5, 5.25, 7.6, [3.4, 2.0, 2.2],
            [["Event", "Run by", "Attendance"],
             ["Actuarial Case Competition finals", "Partner-hosted (SOA)", "40"],
             ["Beltone AI Hackathon", "Partner-run, MADS supported", "not recorded"]],
            rowh=0.32, size=11, align_right_from=2)

    # ---- evidence beside the exhibit ------------------------------------
    K.bullets(sl, 8.4, 1.45, 4.43, 4.5, [
        "14 of the 16 events listed got internal newsletter coverage only; 2 got external coverage",
        "Both externally covered events are partner-run: the SOA Actuarial Case Competition finals (partner-hosted, 40 attendees) and the Beltone AI Hackathon (partner-run, MADS supported, attendance not recorded)",
        "No MADS-run event is listed with external coverage, so MADS' own external reach is unproven, not absent",
        "The Beltone hackathon is recorded as large reach but with no attendance figure, so MADS cannot show what its support produced",
    ], size=12, head="What the coverage split shows")

    K.sowhat(sl, "So what: require an external-coverage plan and recorded attendance for every event MADS supports, or the department's visibility stays borrowed from partners.")

def slide_08(prs, F):
    """Closing page: the ask, the stop line and the decision gate."""
    sl = K.frame(prs,
                 "Approve the shift: fund externally-drawn formats, test larger rooms for the capped workshops, "
                 "and require attendance recording from partners",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx), attendance as reported; "
                 "figures marked + are lower bounds",
                 8, 8)

    # ---- the ask, stated once, with the numbers that carry it -----------------
    K.tb(sl, 0.5, 1.42, 12.33, 0.42,
         [[("The ask: ", True, K.NAVY),
           ("approve the 2027 format shift and the larger-room test before the 2027 planning cycle. "
            "No new budget line is requested; the shift reallocates effort between formats.", False, K.NAVY)]],
         size=14, color=K.NAVY)

    # ---- four actions, each with its number ----------------------------------
    rows = [
        ["#", "Action", "Evidence on the page", "Measure of success"],
        ["1", "Fund externally-drawn formats: flagship, cross-disciplinary, competition and outside-speaker events",
         "Drew 200+, 93, 85 and 70; family average 112 against 33 for routine MADS-run events",
         "Hold the 112 average across the family in 2027"],
        ["2", "Test a larger room for Curve Stitching and GAP",
         "Both filled their rooms at 50/50 and 40/40, so attendance is a ceiling, not demand",
         "Attendance above 50 and above 40 in a larger room"],
        ["3", "Require attendance recording from partners as a condition of MADS support",
         "SOA Regional Symposium and Beltone AI Hackathon have no recorded attendance",
         "Recorded attendance for every supported partner event"],
        ["4", "Stop line: do not fund a third Board Game Night on the current model",
         "Board Game Night fell from 35 to 15, a 57% drop, with the same format",
         "No third edition on the current format"],
    ]
    K.table(sl, 0.5, 1.98, 12.33, [0.42, 4.05, 4.86, 3.0], rows,
            rowh=0.62, size=12, align_right_from=99,
            fmt={(0, c): dict(fill=K.NAVY, bold=True, color=K.WHITE) for c in range(4)},
            hl={4})

    # ---- decision gate and what would change the answer ----------------------
    K.tb(sl, 0.5, 4.72, 6.0, 1.28,
         [[("Decision gate", True, K.ACC)],
          [("Approve the shift and the larger-room test before the 2027 planning cycle. "
            "The gate is the planning cycle, not a date the report gives.", False, K.NAVY)],
          [("What would change the answer: if a larger room leaves Curve Stitching at 50 and GAP at 40, "
            "the cap was the demand and the workshops are not a growth area.", False, K.NAVY)]],
         size=12, color=K.NAVY, space=4)

    K.tb(sl, 6.83, 4.72, 6.0, 1.28,
         [[("What this page rests on", True, K.ACC)],
          [("Attendance as reported for 16 events; two partner-run events have no recorded attendance, "
            "so their reach is not counted in any average on this page.", False, K.NAVY)],
          [("The number of events to shift is not stated: the report does not support a count, "
            "so the ask is the format shift, not a headcount.", False, K.NAVY)]],
         size=12, color=K.NAVY, space=4)

    K.sowhat(sl, "So what: approve the format shift and the larger-room test now; the evidence supports the "
                 "direction, and the larger-room test is what settles the workshop question.")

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
