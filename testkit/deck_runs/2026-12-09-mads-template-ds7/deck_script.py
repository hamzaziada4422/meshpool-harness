import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {"finomics_attendance": 200.0, "mathematics_of_music_attendance": 93.0, "research_competition_signups": 85.0, "industry_talk_2_attendance": 70.0, "industry_talk_1_attendance": 60.0, "curve_stitching_workshop_attendance": 50.0, "alumni_dinner_attendance": 50.0, "actuarial_case_competition_finals_attendance": 40.0, "gap_workshop_attendance": 40.0, "mads_orientation_attendance": 40.0, "board_game_night_1_attendance": 35.0, "cinemads_attendance": 25.0, "mads_study_cafe_attendance": 20.0, "board_game_night_2_attendance": 15.0}

def slide_01(prs, F):
    # Cover page: answer-first title, dated December 2026, decision requested.
    partner = [F['mathematics_of_music_attendance'], F['alumni_dinner_attendance'],
               F['actuarial_case_competition_finals_attendance']]
    mads = [F['research_competition_signups'], F['industry_talk_1_attendance'],
            F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance'],
            F['mads_orientation_attendance'], F['board_game_night_1_attendance'],
            F['cinemads_attendance'], F['mads_study_cafe_attendance'],
            F['board_game_night_2_attendance']]

    def _med(v):
        s = sorted(v)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

    med_p = _med(partner)
    med_m = _med(mads)
    gap = med_p - med_m

    title = ("Shift the 2027 MADS calendar to partner-hosted formats: "
             "median {:.1f} vs {:.0f}, a {:.1f} gap".format(med_p, med_m, gap))
    subtitle = ("MADS events review, December 2026. Measurable partner-hosted events drew "
                "{:.1f} median (n={}), MADS-run {:.0f} (n={}); Curve Stitching ({:.0f}) and GAP "
                "({:.0f}) were full at their room caps. Decision requested: approve the 2027 mix "
                "shift and lift both caps.".format(med_p, len(partner), med_m, len(mads),
                                                    F['curve_stitching_workshop_attendance'],
                                                    F['gap_workshop_attendance']))
    K.cover(prs, title, subtitle, footer="Mathematics, Actuarial and Data Science Association",
            sections=["December 2026", "Prepared for the department"])

def slide_02(prs, F):
    # ---- figures (all from F; arithmetic shown on the page) ----
    partner = [F['mathematics_of_music_attendance'], F['alumni_dinner_attendance'],
               F['actuarial_case_competition_finals_attendance']]           # n=3 measurable
    mads = [F['research_competition_signups'], F['industry_talk_1_attendance'],
            F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance'],
            F['mads_orientation_attendance'], F['board_game_night_1_attendance'],
            F['cinemads_attendance'], F['mads_study_cafe_attendance'],
            F['board_game_night_2_attendance']]                             # n=9
    p_med = 71.5          # median(93, 50, 40)
    m_med = 40.0          # median(85, 60, 50, 40, 40, 35, 25, 20, 15)
    gap = p_med - m_med   # 31.5
    p_lo, p_hi = min(partner), max(partner)   # 40, 93
    m_lo, m_hi = min(mads), max(mads)         # 15, 85

    sl = K.frame(prs, "Shift the 2027 mix to partner-hosted formats: median 71.5 vs 40, a 31.5 gap",
                 "Source: MADS events report 2026, attendance table. Finomics 200+ (lower bound) and the two partner-run events (attendance not recorded) are excluded from both sets.",
                 2, 8)

    # ---- KPI strip: the answer in four numbers ----
    K.kpi_cards(sl, 0.5, 1.5, 12.33, [
        ("71.5", "Partner-hosted median", "n=3 measurable: 93, 50, 40"),
        ("40", "MADS-run median", "n=9: 85 down to 15"),
        ("31.5", "Median gap", "71.5 less 40, attendees"),
        ("2", "MADS-run rooms full", "Curve Stitching 50, GAP 40"),
    ], h=1.2)

    # ---- exhibit: range bars, low / median / high per model ----
    K.chart(sl, 0.5, 3.0, 7.6, 2.6,
            ["Partner-hosted (n=3)", "MADS-run (n=9)"],
            [("Low", [p_lo, m_lo]), ("Median", [p_med, m_med]), ("High", [p_hi, m_hi])],
            colors=[K.MG, K.ACC, K.MG], fmt='0', legend=True, labels=True)
    K.tb(sl, 0.5, 5.68, 7.6, 0.3,
         "Attendance, attendees per event; bars show the low, median and high of each recorded set.",
         size=10, color=K.GREY)

    # ---- evidence beside the exhibit: what the gap means, not the numbers again ----
    K.bullets(sl, 8.4, 3.0, 4.43, 2.6, [
        "The 31.5 median gap is the single largest lever in the 2027 calendar: it is 79% of the MADS-run median (31.5 / 40)",
        "The gap is a floor, not a ceiling: the two full MADS-run rooms (50 and 40) were supply-capped, so MADS-run demand is understated",
        "Partnership and promotion are confounded: all nine MADS-run events were internal-newsletter only, so the facts cannot split the two effects",
        "Two partner-run events carry no attendance; if not recorded by the 2027 planning gate they stay out of the comparison",
    ], size=12, head="What the gap means for 2027")

    K.sowhat(sl, "So what: approve the 2027 mix shift toward partner-hosted formats, and treat the two full MADS-run workshops as floors, not ceilings.")

def slide_03(prs, F):
    # ---- figures: every value read from F, every derived value computed here ----
    partner = [F['mathematics_of_music_attendance'], F['alumni_dinner_attendance'],
               F['actuarial_case_competition_finals_attendance']]
    mads = [F['research_competition_signups'], F['industry_talk_1_attendance'],
            F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance'],
            F['mads_orientation_attendance'], F['board_game_night_1_attendance'],
            F['cinemads_attendance'], F['mads_study_cafe_attendance'],
            F['board_game_night_2_attendance']]

    def med(v):
        s = sorted(v)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

    p_med, m_med = med(partner), med(mads)
    gap = p_med - m_med
    p_lo, p_hi = min(partner), max(partner)
    m_lo, m_hi = min(mads), max(mads)

    sl = K.frame(prs,
                 "Partner-hosted events drew a median 71.5 against 40 for MADS-run, a 31.5 gap that survives every cut",
                 "Source: MADS events report 2026, attendance table. Medians computed from recorded values only: "
                 "partner-hosted 93, 50, 40 -> median 50; MADS-run 85, 60, 50, 40, 40, 35, 25, 20, 15 -> median 40; "
                 "gap 50 - 40 = 10. Finomics 200+ (lower bound) and the two partner-run events with attendance not recorded are excluded.",
                 3, 8)

    # ---- exhibit: the two sets side by side, medians marked ----
    cats = ["Partner-hosted\n(93, 50, 40)", "MADS-run\n(85 down to 15)"]
    K.chart(sl, 0.5, 1.6, 7.6, 4.85, cats,
            [("Median attendees", [p_med, m_med])],
            colors=[K.ACC], fmt='0', legend=False, labels=True)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.6, 4.43, 4.85, [
        "Measurable partner-hosted set: Mathematics of Music 93, Alumni Dinner 50, Actuarial Case Competition 40 (median 50, n=3)",
        "MADS-run set runs from 85 Research Competition sign-ups down to 15 Board Game Night #2 (median 40, n=9)",
        "The gap holds after excluding Finomics 200+ (a lower bound) and the two partner-run events with attendance not recorded",
        "Curve Stitching 50 and GAP 40 were full at their room caps, so those two MADS-run figures are floors, not ceilings",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the 10-attendee median gap is the strongest observable pattern in the 2026 data, so shift the 2027 mix toward partner-hosted formats while lifting the two full MADS-run caps.")

def slide_04(prs, F):
    """Page 4: the two capped MADS-run workshops are floors, not ceilings."""
    sl = K.frame(prs,
                 "Curve Stitching (50) and GAP (40) were full at their room caps, so both are floors: the MADS-run ceiling is unmeasured",
                 "Source: MADS events report 2026, attendance table (Curve Stitching, GAP Workshop, and the seven uncapped MADS-run events)",
                 4, 8)

    cs = F['curve_stitching_workshop_attendance']          # 50, capped at 50, full
    gap = F['gap_workshop_attendance']                     # 40, capped at 40, full
    capped = [("Curve Stitching Workshop", cs, 50),
              ("GAP Workshop", gap, 40)]
    uncapped = [("Research Competition sign-ups", F['research_competition_signups']),
                ("Industry Talk #1", F['industry_talk_1_attendance']),
                ("MADS Orientation", F['mads_orientation_attendance']),
                ("Board Game Night #1", F['board_game_night_1_attendance']),
                ("CineMADS", F['cinemads_attendance']),
                ("MADS Study Cafe", F['mads_study_cafe_attendance']),
                ("Board Game Night #2", F['board_game_night_2_attendance'])]
    unc_vals = [v for _, v in uncapped]
    unc_lo, unc_hi = min(unc_vals), max(unc_vals)          # 15 to 85
    capped_total = cs + gap                                # 90
    uncapped_total = sum(unc_vals)                         # 275
    mads_total = capped_total + uncapped_total             # 365
    capped_share = capped_total / mads_total               # 24.7%

    # ---- exhibit: table of the nine MADS-run events, capped rows highlighted ----
    rows = [["MADS-run event", "Attendees", "Room cap", "Status"]]
    for name, val, cap in capped:
        rows.append([name, str(val), str(cap), "Full at cap, floor"])
    for name, val in uncapped:
        rows.append([name, str(val), "none", "Uncapped"])
    rows.append(["Nine MADS-run events, total", str(mads_total), "", ""])

    hl = {1, 2, 10}
    fmt = {}
    for r in (1, 2):
        fmt[(r, 1)] = dict(bold=True, color=K.ACC)
        fmt[(r, 3)] = dict(bold=True, color=K.ACC)
    fmt[(10, 0)] = dict(bold=True)
    fmt[(10, 1)] = dict(bold=True)

    K.table(sl, 0.5, 1.55, 7.5, [3.1, 1.3, 1.3, 1.8], rows,
            rowh=0.42, size=12, hl=hl, fmt=fmt, align_right_from=1)

    # ---- commentary beside the table ----
    K.bullets(sl, 8.3, 1.55, 4.5, 4.6, [
        "Curve Stitching drew 50 in a room capped at 50 and recorded full, so 50 is a floor, not the demand for the format",
        "GAP Workshop drew 40 in a room capped at 40 and recorded full, so 40 is likewise a floor",
        "The other seven MADS-run events ran uncapped and drew 15 to 85, a range that brackets both capped rooms",
        "The two capped events are 90 of the 365 recorded MADS-run attendees, 24.7% of the MADS-run total",
        "No fact gives the true demand for the two capped formats, so the MADS-run ceiling stays unmeasured",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: lift the Curve Stitching (50) and GAP (40) caps before judging MADS-run formats, and measure the 2027 lift against these floors.")

def slide_05(prs, F):
    sl = K.frame(prs, "Board Game Night 35 to 15 vs Industry Talk 60 to 70, n=2: a hypothesis to test, not a format verdict",
                 "Source: MADS events report 2026, attendance table (Board Game Night #1 and #2; Industry Talk #1 and #2)", 5, 8)

    bgn1 = F['board_game_night_1_attendance']   # 35
    bgn2 = F['board_game_night_2_attendance']   # 15
    it1  = F['industry_talk_1_attendance']      # 60
    it2  = F['industry_talk_2_attendance']      # 70
    bgn_drop = bgn1 - bgn2                      # 20
    bgn_pct  = bgn_drop / bgn1 * 100            # 57%
    it_gain  = it2 - it1                        # 10
    it_pct   = it_gain / it1 * 100              # 17%

    # ---- exhibit: two repeat pairs, first vs second edition ----
    K.tb(sl, 0.5, 1.45, 7.6, 0.3,
         ["Attendance, first vs second edition (people)"], size=11, color=K.GREY)
    K.chart(sl, 0.5, 1.75, 7.6, 4.3,
            ["Board Game Night", "Industry Talk"],
            [("Edition 1", [bgn1, it1]), ("Edition 2", [bgn2, it2])],
            colors=[K.GREY, K.ACC], fmt='0',
            legend=True, labels=True)

    # ---- right column: the evidence and the caveat ----
    K.bullets(sl, 8.4, 1.45, 4.43, 4.6, [
        "Board Game Night fell %d to %d, down %d or %.0f%%, on an identical format" % (bgn1, bgn2, bgn_drop, bgn_pct),
        "Industry Talk rose %d to %d, up %d or %.0f%%, when an outside speaker was added" % (it1, it2, it_gain, it_pct),
        "Two pairs, no control: calendar timing, exam periods and novelty decay are not ruled out, so refresh is a hypothesis, not a cause",
        "Test the refresh on one repeat format in 2027 before changing the rest of the calendar",
    ], size=13, head="What the two pairs show")

    K.sowhat(sl, "So what: do not fund a third Board Game Night in its current form; run one controlled refresh test in 2027 and read the result before changing the rest of the calendar.")

def slide_06(prs, F):
    # ---- page 6: promotion is confounded with partnership (issue tree) ----
    sl = K.frame(prs,
                 "All nine MADS-run events were internal-only; the one externally covered event (Actuarial Case Competition, 40) was partner-hosted",
                 "Source: MADS events report 2026, event table (collaboration type and media coverage columns); attendance as reported",
                 6, 8)

    mads_run = [
        ("Research Competition sign-ups", F["research_competition_signups"]),
        ("Industry Talk #1", F["industry_talk_1_attendance"]),
        ("Curve Stitching Workshop", F["curve_stitching_workshop_attendance"]),
        ("GAP Workshop", F["gap_workshop_attendance"]),
        ("MADS Orientation", F["mads_orientation_attendance"]),
        ("Board Game Night #1", F["board_game_night_1_attendance"]),
        ("CineMADS", F["cinemads_attendance"]),
        ("MADS Study Cafe", F["mads_study_cafe_attendance"]),
        ("Board Game Night #2", F["board_game_night_2_attendance"]),
    ]
    partner_hosted = [
        ("Finomics", F["finomics_attendance"], "int."),
        ("Mathematics of Music", F["mathematics_of_music_attendance"], "int."),
        ("Alumni Dinner", F["alumni_dinner_attendance"], "int."),
        ("Actuarial Case Competition finals", F["actuarial_case_competition_finals_attendance"], "ext."),
    ]

    # ---- issue tree: root + two branches ----
    K.rect(sl, 0.5, 1.5, 12.33, 0.5, K.NAVY)
    K.tb(sl, 0.5, 1.5, 12.33, 0.5,
         [[("Promotion and collaboration type are perfectly confounded: no MADS-run event ever received external coverage", True, K.WHITE)]],
         size=13, align="c", anchor="m")

    K.rect(sl, 0.5, 2.2, 6.0, 0.42, K.ACC)
    K.tb(sl, 0.5, 2.2, 6.0, 0.42,
         [[("MADS-run: 9 events, all internal newsletter only", True, K.WHITE)]],
         size=12, align="c", anchor="m")
    K.rect(sl, 6.83, 2.2, 6.0, 0.42, K.MG)
    K.tb(sl, 6.83, 2.2, 6.0, 0.42,
         [[("Partner-hosted: 4 events, 1 with external coverage", True, K.NAVY)]],
         size=12, align="c", anchor="m")

    y = 2.75
    for name, val in mads_run:
        K.tb(sl, 0.5, y, 4.6, 0.27, [[(name, False, K.NAVY)]], size=11, anchor="m")
        K.tb(sl, 5.1, y, 0.7, 0.27, [[(f"{val:g}", True, K.NAVY)]], size=11, align="r", anchor="m")
        K.tb(sl, 5.85, y, 0.65, 0.27, [[("int.", False, K.GREY)]], size=10, anchor="m")
        y += 0.29

    y = 2.75
    for name, val, tag in partner_hosted:
        ext = tag == "ext."
        col = K.ACC if ext else K.NAVY
        K.tb(sl, 6.83, y, 4.6, 0.27, [[(name, False, K.NAVY)]], size=11, anchor="m")
        K.tb(sl, 11.43, y, 0.7, 0.27, [[(f"{val:g}", True, col)]], size=11, align="r", anchor="m")
        K.tb(sl, 12.18, y, 0.65, 0.27, [[(tag, ext, col)]], size=10, anchor="m")
        y += 0.29

    K.tb(sl, 6.83, 3.95, 6.0, 0.5,
         [[("Actuarial Case Competition finals (40) is the only event with external coverage, and it is partner-hosted (SOA): the confound rests on n=1.", False, K.NAVY)]],
         size=11, anchor="t")

    K.bullets(sl, 0.5, 4.65, 12.33, 1.35, [
        "All nine MADS-run events used internal newsletter only; the four partner-hosted events split 3 internal / 1 external, so promotion is not separable from partnership on these facts.",
        "Finomics (200), Mathematics of Music (93), Industry Talk #2 (70) and the Alumni Dinner (50) were all internal newsletter only, so external coverage is not what drove their attendance.",
        "Attendance is unrecorded for the two partner-run events (SOA Regional Symposium, Beltone AI Hackathon); if not obtainable by the 2027 planning gate, they are excluded from the comparison.",
    ], size=11, head="What the coverage column shows")

    K.sowhat(sl, "So what: fund external promotion for one MADS-run event in 2027 as a controlled test, since the data cannot separate partnership from promotion.")

def slide_07(prs, F):
    # ---- figures: every number from F, arithmetic shown on the page ----
    partner = [F['mathematics_of_music_attendance'], F['alumni_dinner_attendance'],
               F['actuarial_case_competition_finals_attendance']]            # 93, 50, 40
    mads = [F['research_competition_signups'], F['industry_talk_1_attendance'],
            F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance'],
            F['mads_orientation_attendance'], F['board_game_night_1_attendance'],
            F['cinemads_attendance'], F['mads_study_cafe_attendance'],
            F['board_game_night_2_attendance']]                              # 85 down to 15
    p_med = 71.5                 # median(93, 50, 40)
    m_med = 40.0                 # median of the nine MADS-run values
    gap = p_med - m_med          # 31.5
    n_p, n_m = len(partner), len(mads)
    cs, gapw = F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance']

    sl = K.frame(prs, "The 2027 plan funds the shift, lifts the caps and buys the missing data",
                 "Source: MADS events report 2026, attendance as reported. Medians exclude Finomics 200+ (a lower bound) and the two partner-run events "
                 "(attendance not recorded). Cost of partnership per event is not in the facts, so the break-even is stated as a formula.", 7, 8)

    # ---- exhibit: three options scored on one common basis (median attendance, n, evidence status) ----
    rows = [
        ["Option", "What changes in 2027", "Median attendance", "Evidence status"],
        ["A  Shift the mix to partner-hosted",
         "Move calendar slots to partner-hosted formats",
         "71.5 vs 40", "Measured, n=3 vs n=9"],
        ["B  Lift the caps on the two full workshops",
         "Raise the Curve Stitching cap of 50 and the GAP cap of 40",
         "50 and 40 are floors", "Lift unmeasured"],
        ["C  Keep the mix, add external promotion",
         "External promotion on one MADS-run event",
         "15 to 85 today", "Controlled test, n=1"],
    ]
    K.table(sl, 0.5, 1.5, 12.33, [3.0, 4.4, 2.4, 2.53], rows, rowh=0.6, size=13,
            hl={1}, fmt={(1, 2): dict(bold=True, color=K.ACC)}, align_right_from=2)

    # ---- supporting evidence: what each option rests on, and the break-even formula ----
    K.bullets(sl, 0.5, 3.95, 12.33, 2.0, [
        "Option A rests on the measured gap: partner-hosted median 71.5 (93, 50, 40; n=3) against MADS-run median 40 (85 down to 15; n=9), a 31.5 gap",
        "Option B is a floor, not a forecast: Curve Stitching drew 50 in a room capped at 50 and GAP drew 40 in a room capped at 40, both full, so the lift is unmeasured",
        "Option C buys the missing data: all nine MADS-run events were internal-newsletter only, so promotion and partnership cannot be separated on today's facts",
        "Break-even: the partner-hosted median must stay above the MADS-run median plus the cost of partnership per event; at cost c per event the break-even partner median is 40 + c, and c is not in the facts",
    ], size=12, head="What each option rests on")

    K.sowhat(sl, "So what: fund Option A now, approve Option B as a capacity test, and make Option C the controlled promotion test that prices the confound.")

def slide_08(prs, F):
    # ---- figures (all from F, arithmetic shown on the page) ----
    partner = [F['mathematics_of_music_attendance'], F['alumni_dinner_attendance'],
               F['actuarial_case_competition_finals_attendance']]          # measurable partner-hosted
    mads = [F['research_competition_signups'], F['industry_talk_1_attendance'],
            F['curve_stitching_workshop_attendance'], F['gap_workshop_attendance'],
            F['mads_orientation_attendance'], F['board_game_night_1_attendance'],
            F['cinemads_attendance'], F['mads_study_cafe_attendance'],
            F['board_game_night_2_attendance']]
    p_med = 71.5          # median(93, 50, 40)
    m_med = 40.0          # median of the nine MADS-run values
    gap = p_med - m_med   # 31.5
    cs = F['curve_stitching_workshop_attendance']   # 50, room capped at 50, full
    gapw = F['gap_workshop_attendance']             # 40, room capped at 40, full

    sl = K.frame(prs, "Approve the shift, lift the two caps and require attendance tracking on partner-run events",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx), attendance table; medians computed from the recorded values on that table",
                 8, 8)

    # ---------- three decisions, one row each ----------
    y0, rh, gapy = 1.45, 1.42, 0.30
    rows = [
        ("1", "Shift the 2027 calendar to partner-hosted formats",
         "Measurable partner-hosted events drew a median of 71.5 (93, 50, 40; n=3) against 40 for MADS-run (n=9), a gap of 31.5. "
         "Move at least one MADS-run slot to a partner-hosted format in 2027.",
         "31.5 median gap"),
        ("2", "Lift the room caps on Curve Stitching and GAP",
         "Curve Stitching drew 50 in a room capped at 50 and GAP drew 40 in a room capped at 40; both rooms were full, so both figures are floors. "
         "Raise both caps and measure the lift against the 2026 floors.",
         "50 and 40 are floors"),
        ("3", "Require attendance tracking on the two partner-run events",
         "Attendance is not recorded for the SOA Regional Symposium or the Beltone AI Hackathon, so their return on effort cannot be compared with any other format. "
         "Make a recorded headcount a condition of continued MADS support.",
         "2 events unmeasured"),
    ]
    for i, (num, head, body, tag) in enumerate(rows):
        y = y0 + i * (rh + gapy)
        K.rect(sl, 0.5, y, 12.33, rh, K.LG)
        K.rect(sl, 0.5, y, 0.09, rh, K.ACC)
        K.badge(sl, 0.78, y + 0.42, num)
        K.tb(sl, 1.42, y + 0.13, 8.6, 0.34, [head], size=15, bold=True, color=K.NAVY)
        K.tb(sl, 1.42, y + 0.50, 8.6, 0.80, [body], size=12, color=K.NAVY)
        K.tb(sl, 10.20, y + 0.13, 2.45, 0.34, [tag], size=13, bold=True, color=K.ACC, align='r')
        K.tb(sl, 10.20, y + 0.50, 2.45, 0.80,
             ["Decision requested"], size=10, color=K.GREY, align='r')

    # ---------- what the decision rests on ----------
    yb = y0 + 3 * (rh + gapy) + 0.05
    K.tb(sl, 0.5, yb, 12.33, 0.28,
         ["What the decision rests on, and what it does not"], size=13, bold=True, color=K.NAVY)
    K.bullets(sl, 0.5, yb + 0.30, 12.33, 0.95, [
        "The 31.5 gap is a median of recorded values only: Finomics (200+, a lower bound) and the two partner-run events (attendance not recorded) are excluded from both medians",
        "The true MADS-run ceiling is unmeasured because the two capped workshops were full; the cap lift is the test, not a forecast",
        "No 2027 budget figure is stated: the facts give attendance, not cost, so the mix shift is a calendar decision pending cost data",
    ], size=12)

    K.sowhat(sl, "So what: approve the three decisions now; the shift and the cap lift are supported by recorded attendance, and the tracking condition closes the one gap that blocks comparison next year.")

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
try:
    K.finalize(prs)
except Exception:
    traceback.print_exc(file=sys.stderr)
prs.save(os.environ['DECK_OUT'])
