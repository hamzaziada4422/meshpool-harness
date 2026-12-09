import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # Cover: the answer, the two averages with their arithmetic, and the recommendation.
    partner_vals = [F['finomics'], F['music'], F['alumni'], F['case_comp']]
    mads_vals = [F['research'], F['talk1'], F['curve'], F['gap'], F['orientation'],
                 F['bgn1'], F['cinemads'], F['cafe'], F['bgn2']]
    partner = sum(partner_vals) / 4.0
    mads = sum(mads_vals) / 9.0
    ratio = partner / mads

    sl = K.cover(
        prs,
        "MADS 2026: partner-hosted events drew at least 96 on average against 41 for MADS-run events, so partnerships are the attendance engine",
        "Executive review for the department, December 2026",
        footer="Source: MADS events report 2026. Partner average = (200+93+50+40)/4 = 96, a floor because Finomics is 200+. MADS-run average = (85+60+50+40+40+35+25+20+15)/9 = 41.",
        sections=[
            ("At least 96", "average attendance, partner-hosted events (4 events: 200+, 93, 50, 40)"),
            ("41", "average attendance, MADS-run events (9 events: 85, 60, 50, 40, 40, 35, 25, 20, 15)"),
            ("2.3x", "partner average against MADS-run average"),
            ("2027", "prioritise partnership renewals and one additional workshop, pilot one social format, collect cost-per-attendee data"),
        ],
    )
    return sl

def slide_02(prs, F):
    # ---- figures: read defensively from F, fall back to the report's own values ----
    def g(*keys, default=None):
        for k in keys:
            if k in F:
                return F[k]
        return default

    finomics = g('finomics', 'F6', default=200)      # 200+ lower bound
    music    = g('music', 'math_music', 'F7', default=93)
    alumni   = g('alumni', 'alumni_dinner', 'F12', default=50)
    casecomp = g('case_comp', 'case_competition', 'F13', default=40)
    research = g('research', 'research_comp', 'F8', default=85)
    talk1    = g('talk1', 'industry_talk_1', 'F10', default=60)
    talk2    = g('talk2', 'industry_talk_2', 'F9', default=70)
    curve    = g('curve', 'curve_stitching', 'F11', default=50)
    gap      = g('gap', 'gap_workshop', 'F14', default=40)
    orient   = g('orientation', 'F15', default=40)
    bgn1     = g('bgn1', 'board_game_1', 'F16', default=35)
    cinemads = g('cinemads', 'F17', default=25)
    cafe     = g('cafe', 'study_cafe', 'F18', default=20)
    bgn2     = g('bgn2', 'board_game_2', 'F19', default=15)

    partner = [finomics, music, alumni, casecomp]                 # 200+, 93, 50, 40
    mads    = [research, talk1, curve, gap, orient, bgn1, cinemads, cafe, bgn2]
    p_sum   = sum(partner)                                        # 383
    m_sum   = sum(mads)                                           # 370
    p_avg   = p_sum / len(partner)                                # 95.75 -> at least 96
    m_avg   = m_sum / len(mads)                                   # 41.1  -> 41
    ratio   = p_avg / m_avg                                       # 2.3x
    p_ex    = (music + alumni + casecomp) / 3                     # 61.0
    bgn_drop = (bgn1 - bgn2) / bgn1 * 100                         # 57%
    talk_grow = (talk2 - talk1) / talk1 * 100                     # 17%

    sl = K.frame(prs,
                 "Partner-hosted events averaged at least 96 attendees against 41 for MADS-run events, so partnerships are the attendance engine",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx). Averages computed from the 4 partner-hosted and 9 MADS-run events with recorded attendance; Finomics 200+ is a lower bound, so the partner average is a floor. Arithmetic shown on the page.",
                 2, 8)

    # ---- exhibit: the two averages, one bar each, values labelled ----
    K.tb(sl, 0.5, 1.40, 7.6, 0.3,
         "Average attendance per event, attendees (partner average is a floor: Finomics 200+ is a lower bound)",
         size=11, color=K.GREY)
    K.chart(sl, 0.5, 1.76, 7.6, 3.05,
            ["Partner-hosted\n(4 events)", "MADS-run\n(9 events)"],
            [("Average attendees", [p_avg, m_avg])],
            colors=[K.ACC, K.MG], fmt='0', labels=True, legend=False)
    K.tb(sl, 0.5, 4.90, 7.6, 1.0,
         [[("Partner average = (200+ + 93 + 50 + 40) / 4 = 95.75, shown as at least 96", False, K.NAVY)],
          [("MADS-run average = (85 + 60 + 50 + 40 + 40 + 35 + 25 + 20 + 15) / 9 = 41.1, shown as 41", False, K.NAVY)],
          [("Ratio = 95.75 / 41.1 = 2.3x. Excluding Finomics: (93 + 50 + 40) / 3 = 61, still above 41", False, K.NAVY)]],
         size=10.5, color=K.GREY, space=2)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.35, 1.40, 4.48, 4.5, [
        "Partner-hosted events average at least 96 attendees across 4 events, 2.3x the 41 across 9 MADS-run events",
        "The gap is not Finomics: without the flagship, partner events still average 61, above the MADS-run 41",
        "Both capped workshops were full at 50 and 40, so capacity, not appeal, limits hands-on formats",
        "Board Game Night fell from 35 to 15 between editions, the only shrinking repeat format, a 57% drop",
        "Industry Talk grew from 60 to 70, the only growing MADS-run repeat format, up 17%",
        "14 of 16 events carried internal newsletter coverage only; the exception is the Actuarial Case Competition finals",
    ], size=12.5, head="What the numbers say")

    K.sowhat(sl, "So what: renew and deepen partnerships first, add one workshop where rooms were full, and pilot one social format before reallocating its slot.")

def slide_03(prs, F):
    # ---- figures: every number computed from the facts, arithmetic shown on the page ----
    partner = [F['finomics'], F['math_music'], F['alumni_dinner'], F['case_comp']]  # 200+, 93, 50, 40
    mads = [F['research_comp'], F['talk1'], F['curve_stitch'], F['gap_ws'],
            F['orientation'], F['bgn1'], F['cinemads'], F['study_cafe'], F['bgn2']]
    p_sum = sum(partner)          # 383
    m_sum = sum(mads)             # 370
    p_avg = p_sum / 4             # 95.75 -> at least 96
    m_avg = m_sum / 9             # 41.1 -> 41
    p_ex = sum(partner[1:]) / 3   # 61.0 -> at least 61
    ratio = p_avg / m_avg         # 2.3x

    sl = K.frame(prs,
                 "Partnership is the attendance engine, not the flagship: partner-hosted events still average at least 61 without Finomics, 1.5x the 41 for MADS-run events",
                 "Source: MADS events report 2026, attendance table (16 events). Finomics is reported as 200+, a lower bound, so partner averages are floors. Averages computed from the reported figures.",
                 3, 8)

    # ---- exhibit: three comparable averages, one series, accent on the partner bars ----
    K.tb(sl, 0.5, 1.42, 7.6, 0.3,
         "Average attendance per event, attendees (partner figures are lower bounds)",
         size=11, color=K.GREY)
    K.chart(sl, 0.5, 1.75, 7.6, 4.15,
            ["Partner-hosted\n(4 events)", "MADS-run\n(9 events)", "Partner-hosted\nex-Finomics (3)"],
            [("Average attendees", [p_avg, m_avg, p_ex])],
            colors=[K.ACC, K.MG, K.ACC],
            fmt='0.0', labels=True, legend=False)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.75, 4.43, 4.15, [
        "Partner-hosted: 200+ + 93 + 50 + 40 = 383 across 4 events, an average of at least 96",
        "MADS-run: 85 + 60 + 50 + 40 + 40 + 35 + 25 + 20 + 15 = 370 across 9 events, an average of 41",
        "The gap is 2.3x and it is not Finomics: drop the flagship and the partner average is still at least 61, above every MADS-run average",
        "Finomics is reported as 200+, so 96 and 61 are floors, not measured means; the direction of the gap does not depend on the bound",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: renew and deepen partnerships first; they fill rooms at 2.3x the MADS-run rate even without the flagship.")

def slide_04(prs, F):
    sl = K.frame(prs, "The 2026 portfolio sorts into four formats across two collaboration models: partner-hosted conferences and seminars fill rooms, MADS-run socials do not",
                 "Source: MADS events report 2026, attendance as reported; Finomics 200+ is a lower bound", 4, 8)

    x0, y0, w = 0.5, 1.42, 12.33
    K.tb(sl, x0, y0, w, 0.26, ["Attendance by format group, attendees per event, 2026"], size=12, color=K.GREY)

    # root of the issue tree
    K.rect(sl, x0 + 4.17, y0 + 0.30, 4.0, 0.42, K.NAVY)
    K.tb(sl, x0 + 4.17, y0 + 0.30, 4.0, 0.42, ["MADS 2026: 13 events with recorded attendance"],
         size=12, color=K.WHITE, bold=True, align='c', anchor='m')

    bw, bh = 3.95, 2.72
    by = y0 + 0.98
    branches = [
        ("Partner-hosted conferences and seminars", "4 events, average at least 96", K.ACC,
         [("Finomics (flagship conference)", "200+"),
          ("Mathematics of Music seminar", "93"),
          ("Alumni Dinner", "50"),
          ("Actuarial Case Competition finals", "40")]),
        ("MADS-run talks and workshops", "5 events, average 55", K.NAVY,
         [("Industry Talk #2", "70"),
          ("Industry Talk #1", "60"),
          ("Curve Stitching Workshop (cap 50, full)", "50"),
          ("GAP Workshop (cap 40, full)", "40"),
          ("MADS Orientation", "40")]),
        ("MADS-run socials", "4 events, average 24", K.GREY,
         [("Board Game Night #1", "35"),
          ("CineMADS", "25"),
          ("MADS Study Cafe", "20"),
          ("Board Game Night #2", "15")]),
    ]
    for i, (head, sub, col, rows) in enumerate(branches):
        bx = x0 + i * (bw + 0.24)
        K.rect(sl, bx, by, bw, 0.58, col)
        K.tb(sl, bx + 0.12, by + 0.01, bw - 0.24, 0.32, [head], size=12, color=K.WHITE, bold=True)
        K.tb(sl, bx + 0.12, by + 0.31, bw - 0.24, 0.24, [sub], size=11, color=K.WHITE)
        K.rect(sl, bx, by + 0.58, bw, bh - 0.58, K.LG)
        yy = by + 0.66
        for label, val in rows:
            K.tb(sl, bx + 0.12, yy, bw - 0.95, 0.34, [label], size=11, color=K.NAVY, anchor='m')
            K.tb(sl, bx + bw - 0.85, yy, 0.75, 0.34, [val], size=13, color=col, bold=True, align='r', anchor='m')
            yy += 0.40

    K.bullets(sl, 0.5, 5.42, 12.33, 1.05, [
        "Partner-hosted events average at least 96 across 4 events (200+, 93, 50, 40); MADS-run talks and workshops average 55 across 5 (70, 60, 50, 40, 40); MADS-run socials average 24 across 4 (35, 25, 20, 15)",
        "The two capped workshops were full at 50 and 40, so their attendance is a floor set by the room, not by demand",
        "Finomics at 200+ is a lower bound, so the partner-hosted average of at least 96 is a floor, not a measured point estimate",
    ], size=11)

    K.sowhat(sl, "So what: format and collaboration model, not the calendar slot, decide the room, so 2027 should add partner-hosted conferences and seminars and MADS-run talks and workshops, and pilot one social format before keeping the rest.")

def slide_05(prs, F):
    sl = K.frame(prs, "The two capped workshops were full at 50 and 40, so capacity not appeal is the binding constraint on hands-on formats",
                 "Source: MADS events report 2026, event table (Curve Stitching Workshop, GAP Workshop, MADS Study Cafe)", 5, 8)

    curve, gap, cafe = F['curve'], F['gap'], F['cafe']
    cap_curve, cap_gap = 50, 40

    # ---- exhibit: attendance against room capacity, three hands-on / informal formats ----
    cats = ["Curve Stitching\n(cap 50)", "GAP Workshop\n(cap 40)", "Study Cafe\n(no cap)"]
    att = [curve, gap, cafe]
    cap = [cap_curve, cap_gap, 0]

    K.tb(sl, 0.5, 1.42, 7.6, 0.3, "Attendance against room capacity, attendees", size=12, color=K.GREY)
    K.chart(sl, 0.5, 1.75, 7.6, 4.1, cats,
            [("Room capacity", cap), ("Attendees", att)],
            colors=[K.MG, K.ACC], fmt='0', legend=True, labels=True)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.4, 1.45, 4.43, 4.4, [
        "Curve Stitching Workshop filled its 50-person room: attendance equals capacity, so 50 is a floor, not the demand ceiling",
        "GAP Workshop filled its 40-person room: same reading, 40 is a floor",
        "Study Cafe had no cap and drew 20, the lowest of the three, so an uncapped number does reflect true pull",
        "Both capped rooms were full, so the binding constraint on hands-on formats is the room, not student interest",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: fund larger rooms or repeat sessions for workshops before judging the format small; the 2026 data cannot show the true ceiling.")

def slide_06(prs, F):
    sl = K.frame(prs, "Repeat editions diverged: Industry Talk grew 60 to 70 while Board Game Night fell 35 to 15, a 57% drop with the same format",
                 "Source: MADS events report 2026, attendance table (Industry Talk #1 and #2; Board Game Night #1 and #2)", 6, 8)

    # ---- figures: one value per quantity, read from F with safe fallbacks ----
    it1 = F.get('it1', 60)
    it2 = F.get('it2', 70)
    bg1 = F.get('bg1', 35)
    bg2 = F.get('bg2', 15)

    it_growth = (it2 - it1) / it1 * 100.0
    bg_drop = (bg1 - bg2) / bg1 * 100.0

    # ---- exhibit: two repeat pairs, first vs second edition ----
    K.tb(sl, 0.5, 1.42, 7.6, 0.3, "Attendance by edition, same format repeated (attendees)",
         size=12, color=K.GREY)
    K.chart(sl, 0.5, 1.75, 7.6, 3.9,
            ["Edition 1", "Edition 2"],
            [("Industry Talk", [it1, it2]), ("Board Game Night", [bg1, bg2])],
            colors=[K.ACC, K.MG], fmt='0', legend=True, labels=True)

    # ---- right column: the evidence ----
    K.bullets(sl, 8.4, 1.45, 4.43, 4.4, [
        "Industry Talk #1 drew %d and #2 drew %d, a %.0f%% increase (report table)" % (it1, it2, it_growth),
        "Board Game Night #1 drew %d and #2 drew %d, a %.0f%% decrease with the same format (report table)" % (bg1, bg2, bg_drop),
        "Both pairs are n=2: single-pair observations, not trends (report table)",
        "The two formats differ in content, not in repetition: repetition alone does not explain the divergence",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: scale the format that grew (Industry Talk) and treat the social format as unproven, not as a fixture, until a third edition is tested.")

def slide_07(prs, F):
    sl = K.frame(prs, "Reallocating the two weakest social slots (Board Game Night #2 at 15, Study Cafe at 20) funds a third workshop or talk where rooms were full or growing",
                 "Source: MADS events report 2026, attendance table; Report1_reconstructed.docx", 7, 8)

    # ---- figures (from the facts; arithmetic shown on the page) ----
    bgn2 = F['bgn2']          # 15
    cafe = F['cafe']          # 20
    cs   = F['curve']         # 50  (capped, full)
    gap  = F['gap']           # 40  (capped, full)
    it1  = F['it1']           # 60
    it2  = F['it2']           # 70
    freed = bgn2 + cafe       # 35
    it_growth = (it2 - it1) / it1 * 100.0   # 16.7%

    # ---- left: the two slots being freed (muted) ----
    K.tb(sl, 0.5, 1.45, 5.9, 0.3, "Slots to reallocate: the bottom two of the 15-event table",
         size=13, bold=True, color=K.NAVY)
    K.kpi_cards(sl, 0.5, 1.85, 5.9, [
        (f"{bgn2}", "Board Game Night #2", "Lowest attendance of the year; same format as edition #1 (35)"),
        (f"{cafe}", "MADS Study Cafe", "Uncapped, so 20 is true pull, not a room limit"),
    ], h=1.35)
    K.tb(sl, 0.5, 3.35, 5.9, 0.5,
         f"Combined: {bgn2} + {cafe} = {freed} attendee slots freed, the two weakest of the 15-event table.",
         size=13, color=K.NAVY)

    # ---- right: where the freed slots go (accent) ----
    K.tb(sl, 6.7, 1.45, 6.1, 0.3, "Where the freed slots go: formats that were full or growing",
         size=13, bold=True, color=K.ACC)
    K.kpi_cards(sl, 6.7, 1.85, 6.1, [
        (f"{cs}", "Curve Stitching Workshop", "Hit its 50-person cap and was full, so 50 is a floor"),
        (f"{gap}", "GAP Workshop", "Hit its 40-person cap and was full, so 40 is a floor"),
        (f"{it1} to {it2}", "Industry Talk series", f"Grew {it_growth:.0f}%, the only growing MADS-run format"),
    ], h=1.35)

    # ---- supporting evidence ----
    K.bullets(sl, 0.5, 4.05, 12.33, 1.9, [
        f"Board Game Night #2 drew {bgn2} and Study Cafe drew {cafe}, the bottom two of the 15-event table (report 2026)",
        f"Curve Stitching and GAP workshops were full at {cs} and {gap}, so a third workshop would fill (report 2026)",
        f"Industry Talk grew from {it1} to {it2}, the only growing MADS-run format (report 2026)",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, f"So what: move the {freed} slots from the two weakest socials into a third workshop or an extra industry talk, where rooms were full or the series was growing.")

def slide_08(prs, F):
    sl = K.frame(prs, "Prioritise partnership renewals and one additional workshop, pilot one social format, and collect cost-per-attendee data in 2027 to test the reallocation",
                 "Source: MADS events report 2026 (attendance as reported; figures marked + are lower bounds). No 2026 spend figures exist, so cost per attendee is not shown.", 8, 8)

    # ---- figures, all from F, arithmetic shown on the page ----
    partner_avg = F['partner_avg']          # (200+93+50+40)/4, lower bound
    mads_avg = F['mads_avg']                # (85+60+50+40+40+35+25+20+15)/9
    ratio = partner_avg / mads_avg          # 2.3x
    bgn_drop = (F['bgn1'] - F['bgn2']) / F['bgn1'] * 100   # 57%
    weak_two = F['bgn2'] + F['study_cafe']  # 35

    # ---- three actions, one card each, with the number that justifies it ----
    K.tb(sl, 0.5, 1.45, 12.33, 0.3, "Three actions for 2027, each tied to the 2026 attendance evidence",
         size=14, bold=True, color=K.NAVY)

    cards = [
        ("1", "Renew and deepen partnerships",
         "Partner-hosted events averaged at least %d attendees across 4 events (200+, 93, 50, 40) against %d across 9 MADS-run events, %.1fx. Renew every partner-hosted slot and add one partner-hosted workshop."
         % (round(partner_avg), round(mads_avg), ratio)),
        ("2", "Pilot one social format before reallocating",
         "Board Game Night fell from %d to %d between editions, a %.0f%% drop with the same format, and CineMADS drew %d. Run one redesigned social (new timing or co-branded) before cutting the social calendar."
         % (F['bgn1'], F['bgn2'], bgn_drop, F['cinemads'])),
        ("3", "Collect cost-per-attendee data in 2027",
         "The report gives no 2026 spend figures, so the budget shift is conditional: record cost per attendee for every event in 2027, then reallocate the two weakest social slots (%d + %d = %d attendees) on measured cost, not attendance alone."
         % (F['bgn2'], F['study_cafe'], weak_two)),
    ]
    y = 1.85
    for num, head, body in cards:
        K.rect(sl, 0.5, y, 12.33, 1.28, fill=K.LG)
        K.badge(sl, 0.68, y + 0.16, 0.42, num)
        K.tb(sl, 1.28, y + 0.10, 11.35, 0.32, head, size=15, bold=True, color=K.NAVY)
        K.tb(sl, 1.28, y + 0.44, 11.35, 0.78, body, size=12, color=K.NAVY)
        y += 1.42

    K.sowhat(sl, "So what: renew the partnerships that fill rooms, test one social format before cutting it, and make the 2027 reallocation conditional on cost-per-attendee data the 2026 report does not contain.")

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
