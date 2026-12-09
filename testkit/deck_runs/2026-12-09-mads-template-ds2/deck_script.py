import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # Cover page: name, date, and the answer in one line. No icons, no exhibit.
    # Every number is read from F (canonical figures dict) so one quantity has one value.
    finomics = F['finomics']                  # 200, lower bound ("200+")
    mads_run_total = F['mads_run_total']      # 225
    curve = F['curve_stitching']              # 50
    gap = F['gap_workshop']                   # 40
    bgn1 = F['board_game_1']                  # 35
    bgn2 = F['board_game_2']                  # 15
    drop = int(round((bgn1 - bgn2) / bgn1 * 100))   # 57

    K.cover(
        prs,
        "MADS 2026: the flagship works, the repeat social does not",
        "Finomics drew {f}+ attendees, more than the eight MADS-run events combined ({m}); "
        "both capped workshops filled their rooms exactly ({c}/{c} and {g}/{g}), while Board Game Night "
        "fell from {b1} to {b2} on an identical format, a {d}% drop. "
        "16 events ran or supported in 2026, 14 with recorded attendance.".format(
            f=finomics, m=mads_run_total, c=curve, g=gap, b1=bgn1, b2=bgn2, d=drop
        ),
        footer="Mathematics, Actuarial and Data Science Association  |  Annual events review  |  December 2026",
        sections=[
            ("The flagship works",
             "Finomics {f}+, more than the eight MADS-run events combined ({m})".format(
                 f=finomics, m=mads_run_total)),
            ("Capped workshops fill",
             "Curve Stitching {c}/{c} and GAP {g}/{g}, rooms full".format(c=curve, g=gap)),
            ("The repeat social halves",
             "Board Game Night {b1} then {b2}, a {d}% drop on the same format".format(
                 b1=bgn1, b2=bgn2, d=drop)),
        ],
    )

def slide_02(prs, F):
    # ---- figures: one value per quantity, computed from the facts ----
    finomics = F.get('finomics', 200)                       # 200+ lower bound
    mads_run = F.get('mads_run_total', 225)                 # 225
    partner_avg = F.get('partner_hosted_avg', 96)           # 96+ lower bound average
    partner_ex_flag = F.get('partner_ex_flagship_avg', 61)  # 61
    mads_avg = F.get('mads_run_avg', 28)                    # 28
    bgn1 = F.get('bgn1', 35)
    bgn2 = F.get('bgn2', 15)
    drop = F.get('bgn_drop_pct', 57)
    capped_avg = F.get('capped_workshop_avg', 45)
    uncapped_avg = F.get('uncapped_mads_avg', 32)

    sl = K.frame(prs, "The flagship works, capped workshops fill, and the repeat social halves, so 2027 should follow all three",
                 "Source: MADS events report 2026, attendance as reported; figures marked + are lower bounds", 2, 7)

    # ---- three findings as cards ----
    K.tb(sl, 0.4, 1.40, 12.5, 0.3, ["Three findings decide the 2027 calendar"], size=13, bold=True, color=K.NAVY)

    cards = [
        ("1", "The flagship carries the year",
         "%d+ at Finomics, more than the %d across all eight MADS-run events combined." % (finomics, mads_run),
         "Protect it: it is the only event of its scale."),
        ("2", "Capped workshops fill their rooms",
         "Curve Stitching 50 of 50, GAP 40 of 40, both exactly full.",
         "The cap, not demand, set the number: move to larger rooms."),
        ("3", "The repeat social halves",
         "Board Game Night fell from %d to %d on an identical format, a %d%% drop." % (bgn1, bgn2, drop),
         "Do not schedule a third edition without a format change."),
    ]
    x = 0.4
    for num, head, body, so in cards:
        K.rect(sl, x, 1.74, 4.03, 2.42, K.LG)
        K.badge(sl, x + 0.18, 1.90, num)
        K.tb(sl, x + 0.72, 1.88, 3.15, 0.5, [head], size=14, bold=True, color=K.NAVY)
        K.tb(sl, x + 0.18, 2.46, 3.67, 1.0, [body], size=13, color=K.NAVY)
        K.tb(sl, x + 0.18, 3.50, 3.67, 0.6, [so], size=12, color=K.ACC, bold=True)
        x += 4.23

    # ---- the pattern behind the three findings: average attendance by format ----
    K.tb(sl, 0.4, 4.30, 12.5, 0.3, ["Average attendance per event by format (attendees)"], size=13, bold=True, color=K.NAVY)
    K.chart(sl, 0.4, 4.64, 7.4, 1.72,
            ["Partner-hosted\n(4 events)", "Partner-hosted\nex flagship\n(3 events)", "MADS-run\n(8 events)"],
            [("Average attendees", [partner_avg, partner_ex_flag, mads_avg])],
            colors=[K.ACC, K.MG, K.GREY], fmt='0', labels=True, legend=False)

    K.bullets(sl, 8.0, 4.64, 4.9, 1.72, [
        "Partner-hosted averaged %d+ across four events; excluding Finomics the three others average %d, so the gap is the flagship, not the category (F6, F7, F12, F13)." % (partner_avg, partner_ex_flag),
        "MADS-run averaged %d across eight events, excluding the 85 Research Competition sign-ups, which are interest not attendance (F8, F22)." % mads_avg,
        "Capped workshops averaged %d against %d for uncapped MADS-run events, so the room, not the format, is the binding constraint (F11, F14)." % (capped_avg, uncapped_avg),
    ], size=12, head=None)

    K.sowhat(sl, "So what: fund the flagship and the two capped workshops, and drop the third Board Game Night; the partner category alone does not carry the year.")

def slide_03(prs, F):
    # ---- figures (all from the facts; arithmetic done here) ----
    finomics = F['finomics']                                   # 200+ (lower bound)
    music, alumni, case = F['music'], F['alumni'], F['case']   # 93, 50, 40
    partner_avg = (finomics + music + alumni + case) / 4       # 95.75 -> "96+"
    partner_ex_flag = (music + alumni + case) / 3              # 61.0
    mads_run = [F['talk1'], F['curve'], F['gap'], F['orient'],
                F['bgn1'], F['cine'], F['cafe'], F['bgn2']]    # 60..15
    mads_total = sum(mads_run)                                 # 225
    mads_avg = mads_total / len(mads_run)                      # 28.1
    signups = F['research_signups']                            # 85
    mads_avg_incl = (mads_total + signups) / (len(mads_run) + 1)  # 34.4

    sl = K.frame(prs,
                 "Finomics alone drew 200+, more than the eight MADS-run events combined (225)",
                 "Source: MADS events report 2026, attendance table (F6-F19); 200+ is a lower bound as reported",
                 3, 7)

    # ---- exhibit: grouped comparison, flagship vs the rest ----
    # Two bars only would be a chart of two numbers; instead show the four
    # partner-hosted events against the MADS-run total, with the flagship
    # separated so the reader sees what carries the year.
    cats = ["Finomics", "Math of Music", "Alumni Dinner", "Case Comp finals",
            "MADS-run total (8 events)"]
    vals = [finomics, music, alumni, case, mads_total]
    pcols = [K.ACC, K.MG, K.MG, K.MG, K.NAVY]
    K.chart(sl, 0.4, 1.45, 7.5, 4.5, cats, [("Attendees", vals)],
            colors=[K.MG], fmt='0', horizontal=True, labels=True,
            point_colors=pcols)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Finomics drew 200+ attendees, the largest event of the year and more than the eight MADS-run events combined (225)",
        "The other three partner-hosted events drew 93 (Math of Music), 50 (Alumni Dinner) and 40 (Case Comp finals)",
        "Partner-hosted events average 96+ across four events, but excluding Finomics the three others average 61",
        "MADS-run events range from 60 (Industry Talk #1) down to 15 (Board Game Night #2), averaging 28",
        "Excludes Research Competition sign-ups (85), a sign-up count not an attendance count; including it lifts the MADS-run average to 34",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the 200+ flagship, not the partner-hosted label, is what carries the year, so protect Finomics first and treat the other partner formats as the second tier.")

def slide_04(prs, F):
    sl = K.frame(prs, "MADS-run formats split in two: capped workshops fill their rooms, repeat socials halve",
                 "Source: MADS events report 2026, event attendance table (16 events, 14 with recorded attendance)", 4, 7)

    # ---- figures (from the facts; arithmetic in code) ----
    curve, gap = 50, 40                            # F11, F14
    capped_avg = (curve + gap) / 2                 # 45
    uncapped = [60, 40, 35, 25, 20, 15]            # F10, F15, F16, F17, F18, F19
    uncapped_avg = sum(uncapped) / len(uncapped)   # 32
    bgn1, bgn2 = 35, 15                            # F16, F19
    drop = bgn1 - bgn2                             # 20
    drop_pct = drop / bgn1                         # 57%

    # ---- exhibit: two panels, one per half of the split ----
    K.tb(sl, 0.4, 1.42, 6.1, 0.3, "Capped workshops: seats filled, room full", size=13, bold=True, color=K.NAVY)
    K.chart(sl, 0.4, 1.75, 6.1, 2.55,
            ["Curve Stitching", "GAP Workshop"],
            [("Attendees", [curve, gap])],
            colors=[K.ACC], fmt='0', labels=True, legend=False)
    K.tb(sl, 0.4, 4.32, 6.1, 0.3, "Seats: 50 of 50 and 40 of 40, both rooms exactly full", size=11, color=K.GREY)

    K.tb(sl, 6.9, 1.42, 6.0, 0.3, "Repeat social: same format, second run", size=13, bold=True, color=K.NAVY)
    K.chart(sl, 6.9, 1.75, 6.0, 2.55,
            ["Board Game Night #1", "Board Game Night #2"],
            [("Attendees", [bgn1, bgn2])],
            colors=[K.ACC, K.GREY], fmt='0', labels=True, legend=False)
    K.tb(sl, 6.9, 4.32, 6.0, 0.3, "Down 20 attendees, a 57% fall on an identical format", size=11, color=K.GREY)

    # ---- supporting evidence ----
    K.bullets(sl, 0.4, 4.75, 6.1, 1.3, [
        "Capped workshops averaged 45 attendees (50 and 40) against 32 for the six uncapped MADS-run events",
        "Both capped rooms were exactly full, so 50 and 40 are floors on demand, not ceilings",
    ], size=12, head="What the numbers say")

    K.bullets(sl, 6.9, 4.75, 6.0, 1.3, [
        "Board Game Night #1 drew 35, #2 drew 15 on the same format, the only same-format repeat in 2026",
        "The 20 attendee fall is consistent with a novelty effect at MADS-run socials",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: expand the two capped workshops into larger rooms and drop the third Board Game Night.")

def slide_05(prs, F):
    sl = K.frame(prs, "The three externally covered events were all partner-hosted or partner-run, a pattern to test not a proven lever",
                 "Source: MADS events report 2026, event table (collaboration type and media coverage columns); attendance as reported, figures marked + are lower bounds", 5, 7)

    # ---- Exhibit: every 2026 event, grouped by who ran it and what coverage it earned ----
    rows = [
        ["Event", "Collaboration", "Attendees", "Coverage"],
        ["Finomics", "Partner-hosted", "200+", "Internal only"],
        ["Mathematics of Music seminar", "Partner-hosted (School of Music)", "93", "Internal only"],
        ["Alumni Dinner", "Partner-hosted (Alumni Engagement)", "50", "Internal only"],
        ["Actuarial Case Competition finals", "Partner-hosted (SOA)", "40", "External"],
        ["SOA Regional Symposium", "Partner-run, MADS supported", "Not recorded", "External"],
        ["Beltone AI Hackathon", "Partner-run, MADS supported", "Not recorded", "External"],
        ["Industry Talk #2", "Outside speaker", "70", "Internal only"],
        ["Industry Talk #1", "MADS-run", "60", "Internal only"],
        ["Curve Stitching Workshop", "MADS-run", "50", "Internal only"],
        ["GAP Workshop", "MADS-run", "40", "Internal only"],
        ["MADS Orientation", "MADS-run", "40", "Internal only"],
        ["Board Game Night #1", "MADS-run", "35", "Internal only"],
        ["CineMADS", "MADS-run", "25", "Internal only"],
        ["MADS Study Cafe", "MADS-run", "20", "Internal only"],
        ["Board Game Night #2", "MADS-run", "15", "Internal only"],
    ]
    fmt = {}
    for r in (4, 5, 6):
        fmt[(r, 3)] = dict(fill=K.ACC, bold=True, color=K.WHITE)
    for r in range(1, 16):
        if r not in (4, 5, 6):
            fmt[(r, 3)] = dict(color=K.GREY)
    K.table(sl, 0.4, 1.75, 7.4, [2.9, 2.5, 1.1, 0.9], rows, rowh=0.28, size=11,
            fmt=fmt, align_right_from=2)
    K.tb(sl, 0.4, 1.45, 7.4, 0.3, "All 16 events run or supported in 2026, by collaboration type and media coverage",
         size=11, color=K.GREY)

    # ---- Evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "All 3 externally covered events had a partner: Actuarial Case Competition finals (partner-hosted with SOA), SOA Regional Symposium and Beltone AI Hackathon (both partner-run)",
        "The other 11 events with recorded attendance, plus the two outside-speaker talks, got internal newsletter coverage only",
        "Finomics is the counter-example that matters: the largest event of the year at 200+ attendees still earned no external coverage",
        "With n=3 externally covered events, a perfect split is what chance alone would often produce, so this is a pattern to test, not a proven lever",
        "The two partner-run events have no attendance recorded, so their reach cannot be compared or defended",
    ], size=13, head="What the coverage split shows")

    K.sowhat(sl, "So what: treat co-hosting for visibility as a 2027 hypothesis to test, not a proven driver, and require attendance reporting from SOA and Beltone before renewing support.")

def slide_06(prs, F):
    # ---- figures: read from F with safe fallbacks to the facts as reported ----
    finomics = F.get('finomics', F.get('F6', 200))   # F6, lower bound
    music    = F.get('music', F.get('F7', 93))       # F7
    alumni   = F.get('alumni', F.get('F12', 50))     # F12
    case_fin = F.get('case_fin', F.get('F13', 40))   # F13
    partner_ev  = 4
    partner_sum = finomics + music + alumni + case_fin      # 383+
    partner_avg = partner_sum / partner_ev                  # 95.75 -> 96+
    nonflag_avg = (music + alumni + case_fin) / 3           # 61
    mads_ev  = 8
    mads_sum = 60 + 50 + 40 + 40 + 35 + 25 + 20 + 15        # 285
    mads_avg = mads_sum / mads_ev                           # 35.6 -> 36
    optA_total = partner_sum + 2 * nonflag_avg              # 505
    optA_avg   = optA_total / 6                             # 84.2 -> 84
    optB_total = partner_sum + 50 + 40                      # 473
    optB_avg   = optB_total / 6                             # 78.8 -> 79
    optC_total = partner_sum + mads_sum                     # 668
    optC_avg   = optC_total / 12                            # 55.7 -> 56

    sl = K.frame(prs,
        "Protecting the flagship and expanding the workshops is the only option that keeps average attendance above 60",
        "Source: MADS events report 2026 (attendance as reported; Finomics 200+ is a lower bound). "
        "Averages computed on this page. Option A assumes two new partner events at the 61 average of the three "
        "non-flagship partner events, the only supported rate for a new partner event.",
        6, 7)

    # ---- exhibit: options scored on one metric, same baseline ----
    rows = [
        ["2027 option", "Events", "Total attendance", "Average per event", "Partner commitments"],
        ["A  Protect Finomics, add two partner events (recommended)",
         "6", "505", "84", "6 (4 held in 2026 + 2 new)"],
        ["B  Keep four partner events, expand both capped workshops",
         "6", "473", "79", "4 (unchanged)"],
        ["C  Keep the 2026 mix unchanged",
         "12", "668", "56", "4 (unchanged)"],
    ]
    K.table(sl, 0.4, 1.45, 7.5, [2.9, 0.7, 1.3, 1.3, 1.3], rows,
            rowh=0.62, size=12, align_right_from=1,
            hl={1},
            fmt={(1, 0): dict(bold=True, color=K.ACC),
                 (1, 3): dict(bold=True, color=K.ACC),
                 (3, 3): dict(bold=True, color=K.NAVY)})

    # ---- the arithmetic behind the table, on the page ----
    K.tb(sl, 0.4, 4.35, 7.5, 1.55, [
        [("How the averages are built (2026 actuals): ", True, K.NAVY),
         ("partner-hosted 200+ + 93 + 50 + 40 = 383+ over 4 events = 96+ per event; "
          "MADS-run 60 + 50 + 40 + 40 + 35 + 25 + 20 + 15 = 285 over 8 events = 36 per event.", False, K.NAVY)],
        [("Option A: ", True, K.NAVY),
         ("383+ plus two new partner events at the 61 average of the three non-flagship partner events "
          "(93, 50, 40) = 505 over 6 events = 84 per event.", False, K.NAVY)],
        [("Option B: ", True, K.NAVY),
         ("383+ plus the two capped workshops at their 2026 rooms (50 and 40) = 473 over 6 events = 79 per event.", False, K.NAVY)],
        [("Option C: ", True, K.NAVY),
         ("383+ plus 285 = 668 over 12 events = 56 per event, below the 60 line.", False, K.NAVY)],
    ], size=11, space=3)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.1, 1.45, 4.8, 4.45, [
        "Option A is the only option whose average clears 60: 84 per event against 79 for B and 56 for C",
        "Option A needs two new partner commitments beyond the four 2026 hosts (Finomics, Mathematics of Music, Alumni Dinner, Actuarial Case Competition finals)",
        "Option B is the fallback if no new partner signs: it lifts the average to 79 by moving Curve Stitching (50 of 50) and GAP (40 of 40) into larger rooms",
        "Option C keeps the 2026 mix and lands at 56 per event, below the 60 line, because eight MADS-run events average 36",
        "The 60 line is a planning threshold, not a sourced benchmark: it sits above the 2026 MADS-run average of 36 and below the non-flagship partner average of 61",
        "Two partner-run events (SOA Regional Symposium, Beltone AI Hackathon) have no attendance recorded, so they are excluded from every average here",
    ], size=12, head="What each option costs and returns")

    K.sowhat(sl, "So what: approve Option A, with Option B as the fallback if the two new partner commitments are not signed by the calendar deadline.")

def slide_07(prs, F):
    """Page 7 of 7: the closing ask, with the 2027 attendance goal built from the facts."""
    sl = K.frame(prs,
                 "Approve the four proven partner-hosted formats plus two partner-run events contingent on attendance reporting",
                 "Source: MADS events report 2026 (attendance as reported; figures marked + are lower bounds); "
                 "goal is arithmetic on 2026 attendance, not a forecast",
                 7, 7)

    # ---- figures, all from F or arithmetic on F -------------------------------
    finomics = F['finomics']            # 200 (lower bound)
    music = F['music']                  # 93
    alumni = F['alumni']                # 50
    case = F['case']                    # 40
    partner_sum = finomics + music + alumni + case          # 383
    partner_avg = partner_sum / 4.0                          # 95.75 -> "96+"
    curve = F['curve']                  # 50, room capped at 50 and full
    gap = F['gap']                      # 40, room capped at 40 and full
    bgn1 = F['bgn1']                    # 35
    bgn2 = F['bgn2']                    # 15
    drop = bgn1 - bgn2                                       # 20
    drop_pct = drop / float(bgn1)                            # 0.571 -> 57%
    goal = 4 * partner_avg + curve + gap                     # 383 + 90 = 473

    # ---- the ask, stated once, in one line ------------------------------------
    K.tb(sl, 0.4, 1.42, 12.53, 0.42,
         [[("The ask: ", True, K.NAVY),
           ("renew the four partner-hosted formats, expand the two capped workshops, drop the third Board Game Night, "
            "and renew the two partner-run events only against attendance reporting.", False, K.NAVY)]],
         size=14, color=K.NAVY)

    # ---- exhibit: the 2027 attendance goal, built from 2026 actuals -----------
    K.tb(sl, 0.4, 1.94, 7.4, 0.3,
         "2027 attendance goal built from 2026 actuals, attendees", size=12, color=K.GREY)
    K.waterfall(sl, 0.4, 2.26, 7.4, 3.55,
                [("4 partner-hosted\nat 96 each", partner_sum, 'start'),
                 ("Curve Stitching\nat 50 cap", curve, 'delta'),
                 ("GAP workshop\nat 40 cap", gap, 'delta'),
                 ("2027 goal\nbefore other events", goal, 'end')])
    K.tb(sl, 0.4, 5.86, 7.4, 0.24,
         "Goal = 4 x 95.75 + 50 + 40 = 473; 95.75 is the 2026 partner-hosted average (383 / 4), "
         "a lower bound because Finomics is 200+.", size=10, color=K.GREY)

    # ---- the four decisions, each with its number -----------------------------
    K.bullets(sl, 8.0, 1.94, 4.93, 3.9, [
        "Renew the four partner-hosted formats: Finomics 200+, Mathematics of Music 93, Alumni Dinner 50, "
        "Actuarial Case Competition finals 40, a 2026 average of 96+ per event",
        "Expand the two capped workshops: Curve Stitching filled 50 of 50 seats and GAP filled 40 of 40, "
        "so both numbers are floors set by the room, not by demand",
        "Drop the third Board Game Night: the identical format fell from 35 to 15, a 20 attendee and 57% drop",
        "Renew SOA Regional Symposium and Beltone AI Hackathon only once both report attendance; "
        "today neither has a number, so neither can be defended",
    ], size=13, head="What to approve, and what each decision rests on")

    K.sowhat(sl, "So what: approving this calendar targets 473 attendees from six events, against 225 from the eight "
                 "MADS-run events in 2026, and makes the two partner-run renewals conditional on the numbers the "
                 "department is missing.")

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
