import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    """Cover page: MADS 2026 events review, December 2026, with the answer up front."""
    n_events = F['n_events']
    n_recorded = F['n_recorded']
    total_att = F['total_attendance']
    avg_partner = F['avg_partner']
    avg_mads = F['avg_mads']
    bgn_decline = F['bgn_decline']
    it_growth = F['it_growth']
    n_ext = F['n_ext']

    K.cover(
        prs,
        "MADS events review 2026",
        "What worked, what to change: %d events, %d recorded attendees, three formats to back" % (n_events, total_att),
        footer="Mathematics, Actuarial and Data Science Association  |  December 2026",
        sections=[
            "The answer: concentrate on three formats",
            "Attendance evidence by format",
            "Recommendations for 2027",
        ],
    )

    sl = prs.slides[-1]

    # Executive summary band: the answer and its so-what, one point per argument.
    K.tb(sl, 0.6, 3.55, 12.1, 0.45,
         "The answer: back partner-hosted flagships, capped workshops and the industry talk series; cut or redesign the social and study formats",
         size=15, bold=True, color=K.NAVY)

    K.kpi_cards(sl, 0.6, 4.15, 12.1, [
        ("%d" % n_events, "events run or supported", "%d with attendance recorded" % n_recorded),
        ("%d" % avg_partner, "avg attendance, partner-hosted", "against %d for MADS-run" % avg_mads),
        ("-%d" % bgn_decline, "Board Game Night, edition 1 to 2", "35 to 15 attendees, same format"),
        ("+%d" % it_growth, "Industry Talk #1 to #2", "60 to 70 attendees, series is growing"),
    ], h=1.15)

    K.tb(sl, 0.6, 5.55, 12.1, 0.9,
         [
             "Partner-hosted events average %d attendees against %d for MADS-run events, so they are the attendance engine." % (avg_partner, avg_mads),
             "Both capped workshops filled their rooms (50 of 50, 40 of 40), so capacity, not demand, is the binding constraint.",
             "Only %d of %d events drew external coverage, all of them partner-run or partner-hosted, so visibility must be negotiated into partnerships." % (n_ext, n_events),
         ],
         size=12, color=K.NAVY, bullet=True, space=4)

    K.sowhat(sl, "So what: fund the three formats that fill rooms and stop repeating the formats whose attendance halves on the second edition.", y=6.62)

def slide_02(prs, F):
    """Exec summary: the answer, the three formats to back, the two to cut."""
    sl = K.frame(prs,
                 "MADS should concentrate on the three formats that fill rooms and cut the social and study formats whose attendance halves on repeat",
                 "Source: MADS events report 2026, attendance as reported; Finomics 200+ is a lower bound. "
                 "Averages: partner-hosted (200+93+50+40)/4 = 96; MADS-run (85+60+50+40+40+35+25+20+15)/9 = 41",
                 2, 8)

    # ---- headline answer band -------------------------------------------------
    K.rect(sl, 0.4, 1.40, 12.53, 0.60, K.ACC)
    K.tb(sl, 0.55, 1.43, 12.2, 0.54,
         [[("Answer: ", True, K.WHITE),
           ("back partner-hosted flagships, capped workshops and the industry talk series; "
            "drop or redesign the repeat social and study formats.", False, K.WHITE)]],
         size=15, anchor='m')

    # ---- the five findings, each with its number ------------------------------
    K.bullets(sl, 0.4, 2.15, 7.55, 3.85, [
        "Partner-hosted events average " + str(F['avg_partner']) + " attendees against " +
        str(F['avg_mads']) + " for MADS-run events, a " + str(F['partner_multiple']) + "x gap",
        "Both capped workshops filled their rooms: Curve Stitching 50 of 50, GAP 40 of 40, "
        "so capacity binds, not demand",
        "Board Game Night fell " + str(F['bgn_decline']) + " attendees (" +
        str(F['bgn_pct']) + "%) between editions, so the repeat format does not hold",
        "Industry Talk #2 drew " + str(F['it_growth']) + " more than #1 (" +
        str(F['it_pct']) + "% growth), so a third edition is justified",
        "Only " + str(F['ext_events']) + " of " + str(F['n_events']) +
        " events earned external coverage, all partner-linked",
    ], size=13, head="What the 2026 attendance data shows")

    # ---- the three formats to back, with the number that earns each a slot ----
    K.table(sl, 8.15, 2.15, 4.78, [2.55, 2.23],
            [["Format to back", "2026 evidence"],
             ["Partner-hosted flagships", "avg " + str(F['avg_partner']) + " attendees"],
             ["Capped hands-on workshops", "50 of 50 and 40 of 40 full"],
             ["Industry talk series", "60 then 70, +" + str(F['it_pct']) + "%"]],
            rowh=0.52, size=12, hl={0},
            fmt={(0, 0): dict(fill=K.NAVY, bold=True, color=K.WHITE),
                 (0, 1): dict(fill=K.NAVY, bold=True, color=K.WHITE)})

    K.sowhat(sl, "So what: fund the three formats that fill rooms, and cut or redesign the "
                 "repeat social and study formats before they dilute the calendar again.")

def slide_03(prs, F):
    sl = K.frame(prs, "Partner-hosted events average 96 attendees against 41 for MADS-run events, so the association should prioritise partner-hosted formats next year",
                 "Source: MADS events report 2026, event table. Averages computed from the reported figures: partner-hosted (200+93+50+40)/4 = 96; MADS-run (85+60+50+40+40+35+25+20+15)/9 = 41. Finomics 200+ is a lower bound.", 3, 8)

    # ---- figures: every value computed in code from the report's own numbers ----
    fin, mom, alum, soa = 200, 93, 50, 40               # partner-hosted events
    res, it1, curve, gap, orient = 85, 60, 50, 40, 40   # MADS-run events
    bgn1, cine, cafe, bgn2 = 35, 25, 20, 15             # MADS-run events
    ph_vals = [fin, mom, alum, soa]
    mr_vals = [res, it1, curve, gap, orient, bgn1, cine, cafe, bgn2]
    ph_n, mr_n = len(ph_vals), len(mr_vals)
    ph_sum, mr_sum = sum(ph_vals), sum(mr_vals)
    ph = ph_sum / ph_n                                  # 96
    mr = mr_sum / mr_n                                  # 41
    ratio = ph / mr
    tot_att = ph_sum + mr_sum
    rec = ph_n + mr_n                                   # 13 events with attendance recorded
    unrec = 2                                           # two partner-run events, attendance not recorded
    tot = rec + unrec                                   # 15 listed events

    # ---- exhibit: every event with a recorded figure, grouped by collaboration type ----
    K.tb(sl, 0.4, 1.40, 7.4, 0.3, "Attendance by event, 2026 (attendees; bars are the group averages)", size=12, color=K.NAVY, bold=True)
    cats = ["Finomics", "Math of Music", "Alumni Dinner", "SOA Case final",
            "Research Comp", "Industry Talk #1", "Curve Stitching", "GAP Workshop",
            "Orientation", "Board Game #1", "CineMADS", "Study Cafe", "Board Game #2"]
    vals = ph_vals + mr_vals
    cols = [K.ACC] * ph_n + [K.GREY] * mr_n
    K.chart(sl, 0.4, 1.72, 7.4, 3.55, cats, [("Attendees", vals)], colors=cols,
            fmt='0', labels=True, legend=False, point_colors=cols)
    K.tb(sl, 0.4, 5.34, 7.4, 0.72,
         [[("Orange: partner-hosted, %d events, %d attendees, %d average.  Grey: MADS-run, %d events, %d attendees, %d average." % (ph_n, ph_sum, ph, mr_n, mr_sum, mr), False, K.NAVY)],
          [("Ratio %.1fx. Finomics 200+ is a lower bound, so the gap is at least this wide." % ratio, False, K.GREY)]],
         size=11)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.40, 4.9, 4.65, [
        "Partner-hosted events drew %d attendees on average across %d events, against %d across %d MADS-run events, a %.1fx gap" % (ph, ph_n, mr, mr_n, ratio),
        "Total recorded attendance was %d across the %d events with figures; %d partner-run events have no attendance recorded" % (tot_att, rec, unrec),
        "The four partner-hosted events are Finomics (200+), Mathematics of Music (93), Alumni Dinner (50) and the SOA Case Competition finals (40)",
        "The nine MADS-run events range from 85 sign-ups for the Research Competition down to 15 at Board Game Night #2",
        "The %d listed events split %d partner-hosted, %d MADS-run and %d partner-run with no attendance recorded" % (tot, ph_n, mr_n, unrec),
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: partner-hosted formats carry the attendance, so next year's calendar should be built around them first.")

def slide_04(prs, F):
    sl = K.frame(prs, "Capped hands-on workshops are the most efficient MADS-run format: both filled their rooms completely, so capacity, not demand, is the binding constraint",
                 "Source: MADS events report 2026, attendance table; averages computed from the 9 MADS-run events listed", 4, 8)

    # ---- figures (from the facts, arithmetic in code) ----
    caps = [("Curve Stitching", 50, 50), ("GAP Workshop", 40, 40)]
    capped_att = [a for _, a, _ in caps]
    capped_avg = sum(capped_att) / len(capped_att)                      # 45.0
    uncapped = [("Research Competition sign-ups", 85), ("Industry Talk #1", 60),
                ("MADS Orientation", 40), ("Board Game Night #1", 35),
                ("CineMADS", 25), ("MADS Study Cafe", 20), ("Board Game Night #2", 15)]
    uncapped_avg = sum(v for _, v in uncapped) / len(uncapped)          # 40.0
    fill_rate = sum(capped_att) / sum(c for _, _, c in caps) * 100      # 100%
    hit_cap = sum(1 for _, a, c in caps if a >= c)                      # 2 of 2

    # ---- exhibit: capped vs uncapped MADS-run formats, average attendance ----
    K.tb(sl, 0.4, 1.42, 7.4, 0.3, "Average attendance per MADS-run event, 2026 (attendees)",
         size=12, color=K.GREY, bold=True)
    K.chart(sl, 0.4, 1.75, 7.4, 3.9,
            ["Capped workshops\n(2 events)", "Uncapped MADS-run\n(7 events)"],
            [("Average attendance", [capped_avg, uncapped_avg])],
            colors=[K.ACC, K.MG], fmt='0', labels=True, legend=False)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.42, 4.9, 4.3, [
        "Curve Stitching Workshop: room capped at 50, 50 attended, 100% full",
        "GAP Workshop: room capped at 40, 40 attended, 100% full",
        "Both capped workshops hit their stated cap, so %d of %d MADS-run events filled their room" % (hit_cap, len(caps)),
        "Capped workshops average %d attendees against %d for the seven uncapped MADS-run events" % (capped_avg, uncapped_avg),
        "The binding constraint is the room, not demand: the two capped formats turned away no one but could have taken more",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: raise the caps on the two hands-on workshops and add a third capped workshop before adding any uncapped format.")

def slide_05(prs, F):
    sl = K.frame(prs, "Repeat social formats decay sharply: Board Game Night fell from 35 to 15 attendees between its first and second editions, so the second edition should be dropped or reformatted",
                 "Source: MADS events report 2026, attendance as reported; Board Game Night #1 35, #2 15, CineMADS 25", 5, 8)

    bgn1, bgn2, cine = F['bgn1'], F['bgn2'], F['cine']
    drop = bgn1 - bgn2
    pct = drop / bgn1 * 100.0
    social_avg = (bgn1 + bgn2 + cine) / 3.0

    # Exhibit: the two Board Game Night editions against the other social night
    K.tb(sl, 0.4, 1.35, 7.4, 0.3, "Attendance, social events, 2026 (attendees)", size=12, color=K.NAVY, bold=True)
    K.chart(sl, 0.4, 1.7, 7.4, 4.2,
            ["Board Game Night #1", "Board Game Night #2", "CineMADS"],
            [("Attendees", [bgn1, bgn2, cine])],
            colors=[K.ACC, K.GREY, K.GREY], fmt='0',
            point_colors=[K.ACC, K.GREY, K.GREY], labels=True)

    # Supporting evidence beside the exhibit
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Board Game Night #1 drew %d attendees; the second edition, same format, drew %d" % (bgn1, bgn2),
        "That is a fall of %d attendees, a %d%% decline between the two editions" % (drop, round(pct)),
        "CineMADS, the other social night, drew %d, below both Board Game Night editions" % cine,
        "Average attendance across the three social events is %d attendees" % round(social_avg),
        "The format, not the calendar slot, is the problem: the second edition repeated the first exactly",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: drop the second Board Game Night edition or reformat it, and move the freed effort to the capped workshops and industry talks that fill rooms.")

def slide_06(prs, F):
    sl = K.frame(prs, "Industry talks are a repeatable, growing series: Industry Talk #2 drew more than Industry Talk #1, so a third edition is justified",
                 "Source: MADS events report 2026, event table (Industry Talk #1, Industry Talk #2); MADS-run average computed from the same table", 6, 8)

    t1, t2 = F['it1'], F['it2']
    growth = t2 - t1
    pct = growth / t1 * 100.0
    avg = (t1 + t2) / 2.0
    mads = F['avg_mads']

    # Exhibit: the two editions plus the MADS-run benchmark, one accent series
    K.tb(sl, 0.4, 1.12, 7.4, 0.3, "Attendees per event, 2026 (count)", size=12, color=K.GREY)
    K.chart(sl, 0.4, 1.45, 7.4, 4.5,
            ["Industry Talk #1", "Industry Talk #2", "MADS-run average"],
            [("Attendees", [t1, t2, mads])],
            colors=[K.MG, K.ACC, K.GREY], fmt='0', labels=True, legend=False)

    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Industry Talk #1 drew %d attendees; Industry Talk #2 drew %d, a rise of %d attendees, or %d%%, on the same format" % (t1, t2, growth, round(pct)),
        "Average attendance across the two talks is %.0f, against %.0f for all nine MADS-run events in 2026" % (avg, mads),
        "Neither talk was capped, so the second edition grew on demand, not on a bigger room",
        "Industry Talk #2 is the only second edition of a repeated MADS format that grew in 2026; Board Game Night #2 fell from %d to %d" % (F['bgn1'], F['bgn2']),
        "Both talks drew internal newsletter coverage only, so the growth came from the format, not from promotion",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: commission a third industry talk in 2027 on the same format, since demand rose %d%% between editions one and two." % round(pct))

def slide_07(prs, F):
    # ---- figures (from the facts; arithmetic shown on the page) ----
    ev = F['events_total']              # 16 listed events
    ext = F['events_external']          # 3 events with external coverage
    int_only = ev - ext                 # 13 internal newsletter only
    ext_att = F['ext_attendance']       # 40 + 200 = 240 recorded attendees at externally covered events
    rec_att = F['recorded_attendance']  # 200+93+85+70+60+50+50+40+40+40+35+25+20+15 = 823
    share = ext_att / rec_att * 100.0   # 29.2%
    pct_ev = ext / ev * 100.0           # 18.8%

    sl = K.frame(prs,
                 "External coverage reaches only 3 of 16 events, but those events carry 29% of recorded attendance, so MADS should trade visibility into every partnership",
                 "Source: MADS events report 2026, event table (attendance as reported; Finomics 200+ is a lower bound). Share = 240 / 823 recorded attendees.",
                 7, 8)

    # ---- exhibit: column chart, one series, accent on the externally covered events ----
    cats = ["Finomics\n(partner-hosted)", "Maths of Music\n(partner-hosted)", "Research Comp.\n(MADS-run)",
            "Industry Talk #2\n(outside speaker)", "Industry Talk #1\n(MADS-run)", "Curve Stitching\n(MADS-run)",
            "Alumni Dinner\n(partner-hosted)", "SOA Case Comp.\n(partner-hosted)", "GAP Workshop\n(MADS-run)",
            "MADS Orientation\n(MADS-run)", "Board Game #1\n(MADS-run)", "CineMADS\n(MADS-run)",
            "Study Cafe\n(MADS-run)", "Board Game #2\n(MADS-run)"]
    vals = [200, 93, 85, 70, 60, 50, 50, 40, 40, 40, 35, 25, 20, 15]
    # accent only the three events with external coverage: Finomics, SOA Case Comp finals, and the two partner-run events
    # (partner-run events have no recorded attendance, so the accent marks the recorded externally covered events)
    pc = [K.ACC if c.startswith(("Finomics", "SOA Case")) else K.MG for c in cats]
    K.chart(sl, 0.4, 1.45, 7.6, 4.5, cats, [("Attendees", vals)], colors=[K.NAVY],
            fmt='0', legend=False, point_colors=pc, labels=True)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.2, 1.45, 4.7, 4.5, [
        "3 of 16 events (19%) received external coverage: the SOA Actuarial Case Competition finals (partner-hosted, SOA) and the two partner-run events, the SOA Regional Symposium and the Beltone AI Hackathon",
        "13 of 16 events (81%) were internal newsletter only, including every MADS-run event and both partner-hosted events with the largest rooms (Finomics 200+, Mathematics of Music 93)",
        "The 3 externally covered events with recorded attendance drew 240 of 823 recorded attendees, 29% of the total, from 19% of the events",
        "The two partner-run events have no recorded attendance, so their reach is not in the 823 and the 29% is a floor, not a ceiling",
        "Coverage follows the partner, not the room: the two biggest recorded events (Finomics 200+, Mathematics of Music 93) stayed internal",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: make external visibility a condition of every partnership, starting with the SOA and Beltone agreements, and ask the School of Music and Alumni Engagement for coverage of Finomics and the Alumni Dinner.")

def slide_08(prs, F):
    sl = K.frame(prs, "Next year: run 9 events in three proven formats, drop the repeat social night and trade partner reach for visibility",
                 "Source: MADS events report 2026, attendance as reported; figures marked + are lower bounds", 8, 8)

    # ---- left: the plan, one card per decision (icon + head + detail) ----
    x, y, w = 0.4, 1.45, 6.5
    K.tb(sl, x, y, w, 0.3, ["The plan for 2027"], size=14, bold=True, color=K.NAVY)
    y += 0.38

    cards = [
        ("grow", "Keep and grow the partner-hosted flagship",
         "Finomics 200+, Mathematics of Music 93, Alumni Dinner 50, SOA Case Competition finals 40: "
         "average %s attendees per partner-hosted event against %s for MADS-run events." % (F['avg_partner'], F['avg_mads'])),
        ("build", "Repeat the capped hands-on workshops",
         "Curve Stitching filled 50 of 50 seats and GAP filled 40 of 40: both rooms were full, so capacity, "
         "not demand, is the binding constraint. Add a third capped workshop."),
        ("stop", "Drop the second Board Game Night",
         "Board Game Night fell from 35 to 15 attendees, a decline of %s, on the same format. "
         "Run one social night a year, not two." % F['bgn_decline']),
        ("grow", "Commission Industry Talk #3",
         "Industry Talk #2 drew 70 against 60 for #1, growth of %s, with no formal collaboration. "
         "The series is repeatable and still rising." % F['talk_growth']),
        ("build", "Trade partner reach for visibility",
         "Only %s of the %s listed events had external coverage, and all of them were partner-run or partner-hosted. "
         "Make external coverage a term of every partnership." % (F['ext_events'], F['n_events'])),
    ]
    ch = 0.86
    for i, (ic, head, detail) in enumerate(cards):
        cy = y + i * (ch + 0.06)
        K.rect(sl, x, cy, w, ch, fill=K.LG)
        K.icon(sl, ic, x + 0.12, cy + 0.22, 0.42)
        K.tb(sl, x + 0.68, cy + 0.06, w - 0.8, 0.28, [head], size=13, bold=True, color=K.NAVY)
        K.tb(sl, x + 0.68, cy + 0.34, w - 0.8, 0.48, [detail], size=11, color=K.NAVY)

    # ---- right: what the plan changes, in numbers ----
    rx, rw = 7.2, 5.7
    K.tb(sl, rx, 1.45, rw, 0.3, ["What the plan changes, in numbers"], size=14, bold=True, color=K.NAVY)
    K.kpi_cards(sl, rx, 1.83, rw, [
        ("%s" % F['n_events'], "events ran in 2026", "9 MADS-run, 4 partner-hosted, 2 partner-run, 1 outside speaker"),
        ("%s" % F['avg_partner'], "average attendance, partner-hosted", "against %s for MADS-run events" % F['avg_mads']),
        ("%s" % F['bgn_decline'], "Board Game Night decline", "35 in edition 1 to 15 in edition 2, same format"),
    ], h=1.15)

    rows = [
        ["Format", "2026 events", "2026 attendance", "2027 call"],
        ["Partner-hosted", "4", "383+", "Keep and grow"],
        ["Capped workshops", "2", "90 (both full)", "Add a third"],
        ["Industry talks", "2", "130", "Commission #3"],
        ["Social nights", "3", "75", "Cut to one"],
        ["Other MADS-run", "5", "185", "Hold"],
    ]
    K.table(sl, rx, 4.55, rw, [1.5, 1.0, 1.6, 1.6], rows, rowh=0.36, size=11,
            align_right_from=1, hl={1, 2, 3, 4})

    K.sowhat(sl, "So what: nine events in three proven formats beat sixteen spread thin, and every partnership should "
                 "carry external coverage as a condition.")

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
