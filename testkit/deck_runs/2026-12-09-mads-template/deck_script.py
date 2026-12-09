import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {"data_span_years": 32.0, "attendee_count_accuracy_pct": 85.0, "season_theatre_occupancy_pct": 60.0, "africa_share_pct": 73.0, "africa_flood_or_disaster_loss_usd_bn": 3.7, "tabloid_poster_cost_usd": 0.6, "letter_poster_cost_usd": 0.4}

def slide_01(prs, F):
    # Cover: name, date and a short list of what the deck covers (no figures).
    K.cover(
        prs,
        "MADS in 2026: what worked and what to change next year",
        "Mathematics, Actuarial and Data Science Association | December 2026",
        footer="",
        sections=[
            "The answer in brief",
            "Partner-hosted events",
            "Room capacity and demand",
            "Repeated social formats",
            "Industry talks and media",
            "Measuring attendance",
            "Recommendations",
        ],
    )

def slide_02(prs, F):
    # Events: (name, attendees, type); P = partner-hosted, M = MADS-run, O = outside speaker
    ev = [("Finomics", 200, "P"), ("Music seminar", 93, "P"), ("Research Competition", 85, "M"),
          ("Industry Talk #2", 70, "O"), ("Industry Talk #1", 60, "M"), ("Curve Stitching", 50, "M"),
          ("Alumni Dinner", 50, "P"), ("Case finals", 40, "P"), ("GAP Workshop", 40, "M"),
          ("Orientation", 40, "M"), ("Board Game #1", 35, "M"), ("CineMADS", 25, "M"),
          ("Study Cafe", 20, "M"), ("Board Game #2", 15, "M")]
    part = [a for _, a, t in ev if t == "P"]
    mads = [a for _, a, t in ev if t == "M"]
    p_sum, m_sum = sum(part), sum(mads)
    p_avg, m_avg = p_sum / len(part), m_sum / len(mads)
    total = sum(a for _, a, _ in ev)          # every row of the data: 823
    all_avg = total / len(ev)                 # 58.79
    bg1, bg2 = 35, 15
    bg_drop = (bg1 - bg2) / bg1 * 100
    it1, it2 = 60, 70
    it_gain = (it2 - it1) / it1 * 100

    title = ("Partner-hosted events draw %.1fx the MADS-run average and repeat socials lose %.0f%%, "
             "so deepen partnerships, size rooms to demand and redesign socials"
             % (p_avg / m_avg, bg_drop))
    src = ("Source: MADS events report 2026. Averages: partner %d/%d = %.0f (floor, Finomics 200+); "
           "MADS-run %d/%d = %.0f; all %d events %d/%d = %.0f"
           % (p_sum, len(part), p_avg, m_sum, len(mads), m_avg, len(ev), total, len(ev), all_avg))
    sl = K.frame(prs, title, src, 2, 8)

    K.kpi_cards(sl, 0.6, 1.45, 12.1, [
        ("%.0f vs %.0f" % (p_avg, m_avg), "Average attendance, partner-hosted vs MADS-run",
         "%.1fx; partner figure is a floor" % (p_avg / m_avg)),
        ("%.0f" % all_avg, "Average across all %d counted events" % len(ev),
         "%d+ attendees in total" % total),
        ("-%.0f%%" % bg_drop, "Board Game Night, edition 2 vs 1", "%d to %d attendees" % (bg1, bg2)),
        ("+%.0f%%" % it_gain, "Industry Talk #2 vs #1", "%d to %d attendees" % (it1, it2)),
    ], h=1.15)

    rows = [
        ["Finding", "Evidence from 2026", "Next year"],
        ["1  Partners draw the crowds",
         "Partner-hosted average %.0f vs %.0f for MADS-run" % (p_avg, m_avg), "Deepen partnerships"],
        ["2  Demand exceeds rooms",
         "Music seminar over capacity; two workshops full at their caps", "Size rooms to demand"],
        ["3  Repeat socials fade",
         "Board Game Night fell %d to %d (-%.0f%%), same format" % (bg1, bg2, bg_drop),
         "Redesign or cut socials"],
        ["4  Outside voices lift reach",
         "Talk #2 up %.0f%%; 3 of 16 events had external coverage, all partner-linked" % it_gain,
         "Book outside speakers"],
        ["5  Counts understate reach",
         "Finomics is 200+; 2 events have no count", "Measure every event"],
    ]
    K.table(sl, 0.6, 2.9, 12.1, [3.2, 6.3, 2.6], rows, rowh=0.5, size=14,
            fmt={(i, 0): dict(bold=True) for i in range(1, 6)})
    K.sowhat(sl, "So what: back what already draws people (partners, speakers, full rooms) and fix what fades (repeat socials, uncounted events).")

def slide_03(prs, F):
    # Attendance from the MADS events report 2026 (label, attendees, type: P partner-hosted, M MADS-run, O outside speaker)
    ev = [("Finomics", 200, "P"), ("Music", 93, "P"), ("Research", 85, "M"), ("Talk #2", 70, "O"),
          ("Talk #1", 60, "M"), ("Curve", 50, "M"), ("Alumni", 50, "P"), ("SOA finals", 40, "P"),
          ("GAP", 40, "M"), ("Orient.", 40, "M"), ("Games #1", 35, "M"), ("Cine", 25, "M"),
          ("Cafe", 20, "M"), ("Games #2", 15, "M")]
    ev.sort(key=lambda e: -e[1])
    part = [e[1] for e in ev if e[2] == "P"]
    mads = [e[1] for e in ev if e[2] == "M"]
    outs = [e[1] for e in ev if e[2] == "O"]
    p_tot, m_tot, o_tot = sum(part), sum(mads), sum(outs)
    all_tot = sum(e[1] for e in ev)
    assert all_tot == p_tot + m_tot + o_tot and len(ev) == 14
    p_avg, m_avg = p_tot / len(part), m_tot / len(mads)
    ratio, gap = p_avg / m_avg, p_avg - m_avg
    share = p_tot / all_tot
    ev_share = len(part) / len(ev)
    p_ex_list = [e[1] for e in ev if e[2] == "P" and e[0] != "Finomics"]
    p_ex = sum(p_ex_list) / len(p_ex_list)  # partner events without Finomics
    ratio_ex = p_ex / m_avg
    pl = "+".join(str(v) for v in part)
    ml = "+".join(str(v) for v in mads)

    sl = K.frame(prs, f"Partner-hosted events average {p_avg:.0f} attendees, {ratio:.1f} times the {m_avg:.0f} of MADS-run events",
                 f"Source: MADS events report 2026; {len(ev)} events with recorded attendance, {p_tot} partner + {m_tot} MADS-run + {o_tot} outside speaker = {all_tot} (at least, Finomics is 200+)",
                 3, 8)

    K.tb(sl, 0.4, 1.45, 7.6, 0.35, "Attendance per event, 2026 (attendees)", size=14, bold=True)
    lx = 0.4
    for lab, col, w in [("Partner-hosted", K.ACC, 1.5), ("MADS-run", K.GREY, 1.1), ("Outside speaker", K.NAVY, 1.6)]:
        K.rect(sl, lx, 1.93, 0.16, 0.16, col)
        K.tb(sl, lx + 0.22, 1.86, w, 0.3, lab, size=12)
        lx += w + 0.5
    cmap = {"P": K.ACC, "M": K.GREY, "O": K.NAVY}
    K.chart(sl, 0.4, 2.2, 7.6, 3.2, [e[0] for e in ev], [("Attendance", [e[1] for e in ev])],
            fmt='0', legend=False, point_colors=[cmap[e[2]] for e in ev])

    K.kpi_cards(sl, 8.3, 1.45, 4.6,
                [(f"{p_avg:.0f}", "Partner-hosted average", f"{len(part)} events, a floor"),
                 (f"{m_avg:.0f}", "MADS-run average", f"{len(mads)} events")], h=1.15)
    K.bullets(sl, 8.3, 2.75, 4.6, 2.65, [
        f"{len(part)} partner events drew {p_tot} attendees, {share:.0%} of the {all_tot} recorded",
        f"The gap is {gap:.0f} attendees per event, or {ratio:.1f}x",
        f"Without Finomics they still average {p_ex:.0f}, {ratio_ex:.1f}x MADS-run",
        "Finomics is recorded as 200+, so partner figures are floors"], size=14)

    K.tb(sl, 0.4, 5.45, 12.5, 0.6,
         f"Partner-hosted: {pl} = {p_tot}, / {len(part)} = {p_avg:.0f}. MADS-run: {ml} = {m_tot}, / {len(mads)} = {m_avg:.0f}. "
         f"Total: {p_tot} + {m_tot} + {o_tot} (Industry Talk #2, outside speaker, in neither average) = {all_tot}; "
         f"share {p_tot} / {all_tot} = {share:.0%}. Research Competition counts sign-ups only.", size=10)
    K.sowhat(sl, f"So what: partner-hosted events are {ev_share:.0%} of our events but {share:.0%} of recorded attendance, so deepen partnerships first.")

def _p04_data():
    ev = {"Mathematics of Music seminar": 93, "Curve Stitching Workshop": 50, "GAP Workshop": 40}
    return ev, 200 + 93 + 85 + 70 + 60 + 50 + 50 + 40 + 40 + 40 + 35 + 25 + 20 + 15

def _p04_data():
    ev = {"Finomics": 200, "Mathematics of Music seminar": 93, "Research Competition sign-ups": 85,
          "Industry Talk #2": 70, "Industry Talk #1": 60, "Curve Stitching Workshop": 50,
          "Alumni Dinner": 50, "Actuarial Case Competition finals": 40, "GAP Workshop": 40,
          "MADS Orientation": 40, "Board Game Night #1": 35, "CineMADS": 25,
          "MADS Study Cafe": 20, "Board Game Night #2": 15}
    return ev, sum(ev.values())

def _p04_data():
    # Recorded 2026 attendance per event (MADS events report 2026); Finomics is recorded as 200+
    ev = {"Finomics (200+)": 200, "Mathematics of Music seminar": 93, "Research Competition sign-ups": 85,
          "Industry Talk #2": 70, "Industry Talk #1": 60, "Curve Stitching Workshop": 50, "Alumni Dinner": 50,
          "Actuarial Case Competition finals": 40, "GAP Workshop": 40, "MADS Orientation": 40,
          "Board Game Night #1": 35, "CineMADS": 25, "MADS Study Cafe": 20, "Board Game Night #2": 15}
    return ev, sum(ev.values())

def slide_04(prs, F):
    ev, total = _p04_data()
    music = ev["Mathematics of Music seminar"]
    curve = ev["Curve Stitching Workshop"]
    gap = ev["GAP Workshop"]
    three = music + curve + gap
    workshops = curve + gap
    share = round(100 * three / total)
    n = len(ev)
    sl = K.frame(prs, "Demand exceeds room capacity for our best-fit academic events, so we are turning people away",
                 f"Source: MADS events report 2026. Total {total} = sum of the {n} recorded counts (Finomics counted as 200, "
                 f"recorded as 200+); {three} = {music} + {curve} + {gap}; share = {three} / {total}", 4, 8)
    K.tb(sl, 0.6, 1.4, 7.0, 0.35,
         "Recorded attendance by event, 2026, attendees (full or over-capacity events highlighted)",
         size=14, bold=True, color=K.NAVY)
    order = sorted(ev.items(), key=lambda kv: kv[1])  # ascending so the largest bar sits on top
    cats = [k for k, _ in order]
    vals = [v for _, v in order]
    hot = {"Mathematics of Music seminar", "Curve Stitching Workshop", "GAP Workshop"}
    pc = [K.ACC if c in hot else K.MG for c in cats]
    K.chart(sl, 0.6, 1.8, 7.0, 4.2, cats, [("Attendees", vals)], fmt='0', horizontal=True,
            legend=False, point_colors=pc)
    K.bullets(sl, 7.9, 1.4, 4.8, 4.6, [
        f"The Music seminar drew {music}, the second-largest recorded event, and ran slightly over its room",
        f"Curve Stitching ({curve}) and GAP ({gap}) were both full at their caps, so demand is at least {workshops} seats",
        f"The three events drew {three} people, {share}% of the {total} recorded attendance",
        "Room capacity for the Music seminar and the number turned away are not recorded; this page rests on the counts shown",
    ], size=14, head="What the numbers say")
    K.sowhat(sl, "So what: book larger rooms for these three formats and keep waiting lists to measure unmet demand.")

def _p05_data():
    ev = [("Board Game Night #1", 35), ("CineMADS", 25),
          ("MADS Study Cafe", 20), ("Board Game Night #2", 15)]
    bg1, bg2 = 35, 15
    drop = bg1 - bg2
    pct = round(100 * drop / bg1)
    social = sum(v for _, v in ev)
    mads_run = [85, 60, 50, 40, 40, 35, 25, 20, 15]
    avg_run = round(sum(mads_run) / len(mads_run))
    avg_soc = round(social / len(ev))
    return ev, bg1, bg2, drop, pct, social, avg_run, avg_soc

def _p05_data():
    bg1, bg2 = 35, 15
    cinema, cafe = 25, 20
    drop = bg1 - bg2
    pct = round(drop / bg1 * 100)
    social = bg1 + cinema + cafe + bg2
    run = [85, 60, 50, 40, 40, 35, 25, 20, 15]
    avg_run = round(sum(run) / len(run))
    avg_soc = round(social / 4)
    return bg1, bg2, cinema, cafe, drop, pct, social, avg_run, avg_soc, len(run), sum(run)

def _p05_data():
    # Attendance as reported in the MADS events report 2026
    ev = {"bg1": 35, "bg2": 15, "cinema": 25, "cafe": 20}
    run = [85, 60, 50, 40, 40, 35, 25, 20, 15]  # the nine MADS-run events
    drop = ev["bg1"] - ev["bg2"]
    pct = round(drop / ev["bg1"] * 100)
    social = sum(ev.values())
    return ev, drop, pct, social, round(sum(run) / len(run)), len(run), sum(run), round(social / 4)

def slide_05(prs, F):
    ev, drop, pct, social, avg_run, n_run, tot_run, avg_soc = _p05_data()
    bg1, bg2, cinema, cafe = ev["bg1"], ev["bg2"], ev["cinema"], ev["cafe"]
    sl = K.frame(
        prs,
        f"Board Game Night lost {pct}% of its audience on the second run, so repeated casual socials need a redesign or a cut",
        "Source: MADS events report 2026 (attendance as reported); arithmetic in footnote",
        5, 8)

    K.tb(sl, 0.6, 1.45, 6.4, 0.3,
         "Attendance at the four social sessions, 2026, attendees",
         size=14, bold=True)
    K.chart(sl, 0.6, 1.8, 6.4, 3.7,
            ["Board Game Night #1", "CineMADS", "Study Cafe", "Board Game Night #2"],
            [("Attendees", [bg1, cinema, cafe, bg2])],
            colors=[K.NAVY], fmt='0', legend=False,
            point_colors=[K.NAVY, K.MG, K.MG, K.ACC])
    K.tb(sl, 0.6, 5.55, 6.4, 0.5,
         f"Drop: {bg1} - {bg2} = {drop}; {drop} / {bg1} = {pct}%. Socials: {bg1} + {cinema} + {cafe} + {bg2} = {social}; "
         f"{social} / 4 = {avg_soc}. MADS-run: {tot_run} / {n_run} = {avg_run}.",
         size=10, color=K.GREY)

    K.bullets(sl, 7.3, 1.45, 5.4, 4.55, [
        f"Board Game Night fell from {bg1} to {bg2} attendees, down {drop} or {pct}%, with the same format",
        f"The four social sessions drew {social} attendees combined",
        f"That is {avg_soc} per session, against {avg_run} across the {n_run} MADS-run events",
        f"Study Cafe had no cap and drew {cafe}, so low turnout is not a room limit",
        "Two editions are a small sample, and the report gives no reason for the drop",
    ], size=14, head="What the numbers say")

    K.sowhat(sl, "So what: do not run a third identical Board Game Night; redesign the format or drop it and move the effort to events that fill rooms.")

def slide_06(prs, F):
    # Page figures, all from the MADS events report 2026 (16 rows)
    events = [  # (name, attendees or None, type, external coverage)
        ("Finomics", 200, "partner", False), ("Music seminar", 93, "partner", False),
        ("Research Competition", 85, "mads", False), ("Industry Talk #2", 70, "speaker", False),
        ("Industry Talk #1", 60, "mads", False), ("Curve Stitching", 50, "mads", False),
        ("Alumni Dinner", 50, "partner", False), ("Case finals", 40, "partner", True),
        ("GAP Workshop", 40, "mads", False), ("Orientation", 40, "mads", False),
        ("Board Game #1", 35, "mads", False), ("CineMADS", 25, "mads", False),
        ("Study Cafe", 20, "mads", False), ("Board Game #2", 15, "mads", False),
        ("SOA Symposium", None, "supported", True), ("Beltone Hackathon", None, "supported", True),
    ]
    talk1, talk2 = 60, 70
    gain = talk2 - talk1
    gain_pct = round(gain / talk1 * 100)
    n = len(events)
    order = ["mads", "speaker", "partner", "supported"]
    short = {"mads": "MADS-run", "speaker": "Outside speaker",
             "partner": "Partner-hosted", "supported": "Partner-run, MADS supported"}
    tot = {t: sum(1 for e in events if e[2] == t) for t in order}
    ex = {t: sum(1 for e in events if e[2] == t and e[3]) for t in order}
    ext = sum(ex.values())
    no_count = sum(1 for e in events if e[1] is None)
    partner_n = tot["partner"] + tot["supported"]
    partner_ext = ex["partner"] + ex["supported"]
    other_n = n - partner_n
    other_ext = ext - partner_ext

    sl = K.frame(
        prs,
        "Industry talks with outside speakers grew audience %d%%, and only partner-linked events earned external media coverage" % gain_pct,
        "Source: MADS events report 2026 (%d events); arithmetic: (%d - %d) / %d = %d%%; events counted by collaboration type"
        % (n, talk2, talk1, talk1, gain_pct),
        6, 8)

    K.tb(sl, 0.4, 1.45, 7.0, 0.4,
         "Events by media coverage and collaboration type, number of events (n = %d)" % n,
         size=14, bold=True, color=K.NAVY)

    cats = ["%s (%d)" % (short[t], tot[t]) for t in order]
    K.chart(sl, 0.4, 1.9, 7.0, 2.55, cats,
            [("External coverage", [ex[t] for t in order]),
             ("Internal newsletter only", [tot[t] - ex[t] for t in order])],
            colors=[K.ACC, K.MG], fmt='0', stacked=True, horizontal=True, legend=True)

    K.kpi_cards(sl, 0.4, 4.75, 7.0, [
        ("+%d%%" % gain_pct, "Talk #2 vs Talk #1", "%d vs %d attendees" % (talk2, talk1)),
        ("%d of %d" % (ext, n), "events covered externally", "all partner-linked"),
        ("%d of %d" % (no_count, n), "no attendance recorded", "Symposium, Hackathon"),
    ], h=1.15)

    K.bullets(sl, 7.7, 1.45, 5.2, 4.55, [
        "Talk #2, with an outside speaker, drew %d against %d for Talk #1, which had no formal collaboration: +%d, or +%d%%" % (talk2, talk1, gain, gain_pct),
        "%d of %d events earned external coverage: the SOA case finals, the SOA Symposium and the Beltone Hackathon" % (ext, n),
        "%d of %d partner-linked events were covered, against %d of %d MADS-run or outside-speaker events" % (partner_ext, partner_n, other_ext, other_n),
        "%d events (Symposium, Hackathon) have no recorded attendance, so their reach is unmeasured" % no_count,
    ], size=14, head="What the numbers say")

    K.sowhat(sl, "So what: keep booking outside speakers for talks and take partner-linked events to external media; one pair of talks is a signal, not proof.")

def _p07_data():
    # (event, attendees or None, record status), from the MADS events report 2026
    return [("Finomics", 200, "lower"), ("Mathematics of Music seminar", 93, "exact"),
            ("Research Competition sign-ups", 85, "signup"), ("Industry Talk #2", 70, "exact"),
            ("Industry Talk #1", 60, "exact"), ("Curve Stitching Workshop", 50, "exact"),
            ("Alumni Dinner", 50, "exact"), ("Actuarial Case Competition finals", 40, "exact"),
            ("GAP Workshop", 40, "exact"), ("MADS Orientation", 40, "exact"),
            ("Board Game Night #1", 35, "exact"), ("CineMADS", 25, "exact"),
            ("MADS Study Cafe", 20, "exact"), ("Board Game Night #2", 15, "exact"),
            ("SOA Regional Symposium", None, "none"), ("Beltone AI Hackathon", None, "none")]

def _p07_data():
    # (event, recorded attendance or None, record status)
    return [
        ("Finomics", 200, "lower"),
        ("Mathematics of Music seminar", 93, "exact"),
        ("Research Competition sign-ups", 85, "signup"),
        ("Industry Talk #2", 70, "exact"),
        ("Industry Talk #1", 60, "exact"),
        ("Curve Stitching Workshop", 50, "exact"),
        ("Alumni Dinner", 50, "exact"),
        ("Actuarial Case Competition finals", 40, "exact"),
        ("GAP Workshop", 40, "exact"),
        ("MADS Orientation", 40, "exact"),
        ("Board Game Night #1", 35, "exact"),
        ("CineMADS", 25, "exact"),
        ("MADS Study Cafe", 20, "exact"),
        ("Board Game Night #2", 15, "exact"),
        ("SOA Regional Symposium", None, "none"),
        ("Beltone AI Hackathon", None, "none"),
    ]

def _p07_data():
    # (event, attendance or None, status) from the MADS events report 2026
    return [
        ("Finomics", 200, "lower"),
        ("Mathematics of Music seminar", 93, "exact"),
        ("Research Competition sign-ups", 85, "signup"),
        ("Industry Talk #2", 70, "exact"),
        ("Industry Talk #1", 60, "exact"),
        ("Curve Stitching Workshop", 50, "exact"),
        ("Alumni Dinner", 50, "exact"),
        ("Actuarial Case Competition finals", 40, "exact"),
        ("GAP Workshop", 40, "exact"),
        ("MADS Orientation", 40, "exact"),
        ("Board Game Night #1", 35, "exact"),
        ("CineMADS", 25, "exact"),
        ("MADS Study Cafe", 20, "exact"),
        ("Board Game Night #2", 15, "exact"),
        ("SOA Regional Symposium", None, "none"),
        ("Beltone AI Hackathon", None, "none"),
    ]

def slide_07(prs, F):
    ev = _p07_data()
    n_all = len(ev)
    counted = [a for _, a, _ in ev if a is not None]
    total = sum(counted)
    n_counted = len(counted)
    n_exact = sum(1 for e in ev if e[2] == "exact")
    n_lower = sum(1 for e in ev if e[2] == "lower")
    n_signup = sum(1 for e in ev if e[2] == "signup")
    n_none = sum(1 for e in ev if e[2] == "none")
    n_gap = n_lower + n_signup + n_none
    signups = [a for _, a, s in ev if s == "signup"][0]
    sum_txt = "+".join(str(a) for a in counted)

    sl = K.frame(prs, "Recorded attendance understates reach, so next year we must measure every event consistently",
                 "Source: MADS events report 2026 (Report1_reconstructed.docx); attendance as reported, figures marked + are lower bounds; totals are our arithmetic on the report", 7, 8)

    K.tb(sl, 0.4, 1.45, 6.6, 0.35,
         [f"The {n_gap} of {n_all} events with an incomplete attendance record, as reported"],
         size=14, bold=True, color=K.NAVY)
    rows = [
        ["Event", "Recorded", "What is missing"],
        ["Finomics", "200+", "Exact turnout"],
        ["Research Competition", f"{signups} sign-ups", "Submissions"],
        ["SOA Regional Symposium", "None", "Any head count"],
        ["Beltone AI Hackathon", "None", "Any head count"],
    ]
    fmt = {(r, 1): dict(bold=True, color=K.NAVY) for r in range(1, 5)}
    K.table(sl, 0.4, 1.85, 6.6, [2.9, 1.6, 2.1], rows, rowh=0.6, size=14, fmt=fmt)
    K.tb(sl, 0.4, 5.0, 6.6, 1.0,
         [f"Recorded total = {sum_txt} = {total} across {n_counted} events with a count, "
          f"of which {n_exact} are exact counts. Finomics (200+) and the {signups} sign-ups are already in it; "
          f"the {n_none} unrecorded events add nothing to it."],
         size=12, color=K.NAVY)

    K.bullets(sl, 7.3, 1.45, 5.6, 4.55, [
        f"At least {total} attendees are recorded over {n_counted} events; Finomics is logged as 200+, so this is a floor",
        f"Only {n_exact} of {n_all} events have an exact count; {n_gap} are a lower bound, sign-ups only or unrecorded",
        "Both partner-run events with no count earned external coverage and are logged as large reach",
        f"{signups} students signed up to the Research Competition; submissions are not yet counted",
        "The size of the understatement cannot be measured from this report",
    ], size=14, head="What the numbers say")

    K.sowhat(sl, "So what: record a head count, a sign-up count and a lower-bound flag for every event, partner-run ones included, from the first event next year.")

def _p08_figs():
    # attendance as reported in the MADS events report 2026 (Finomics '200+' counted as 200)
    partner = {"Finomics": 200, "Music seminar": 93, "Alumni Dinner": 50, "SOA case finals": 40}
    mads = {"Research sign-ups": 85, "Industry Talk #1": 60, "Curve Stitching": 50, "GAP Workshop": 40,
            "Orientation": 40, "Board Game #1": 35, "CineMADS": 25, "Study Cafe": 20, "Board Game #2": 15}
    p_avg = sum(partner.values()) / len(partner)
    m_avg = sum(mads.values()) / len(mads)
    bg1, bg2 = mads["Board Game #1"], mads["Board Game #2"]
    it1, it2 = mads["Industry Talk #1"], 70
    socials = bg1 + bg2 + mads["CineMADS"] + mads["Study Cafe"]
    return dict(p_avg=p_avg, m_avg=m_avg, ratio=p_avg / m_avg, p_sum=sum(partner.values()),
                m_sum=sum(mads.values()), bg1=bg1, bg2=bg2, bg_drop=(bg1 - bg2) / bg1 * 100,
                it1=it1, it2=it2, it_gain=(it2 - it1) / it1 * 100, socials=socials,
                cap_cs=50, cap_gap=40, n_events=16, n_ext=3, n_norec=2)

def slide_08(prs, F):
    d = _p08_figs()
    title = ("Next year we should deepen partnerships, size rooms to demand, redesign socials, "
             "book outside speakers and count every event")
    src = (f"Source: MADS events report 2026. Averages: partner-hosted ({d['p_sum']}/4) = {d['p_avg']:.0f}; "
           f"MADS-run ({d['m_sum']}/9) = {d['m_avg']:.0f}; Finomics '200+' counted as 200")
    sl = K.frame(prs, title, src, 8, 8)
    K.tb(sl, 0.6, 1.4, 12.1, 0.3,
         "2027 recommendations and the 2026 evidence behind each, attendees per event", size=14, color=K.GREY)
    rows = [
        ["#", "Recommendation", "2026 evidence", "Move for 2027"],
        ["1", "Deepen partnerships",
         f"Partner-hosted events average {d['p_avg']:.0f} attendees against {d['m_avg']:.0f} for MADS-run, {d['ratio']:.1f}x",
         "Co-host more with School of Music, Alumni Engagement and SOA"],
        ["2", "Size rooms to demand",
         f"Curve Stitching full at its {d['cap_cs']} cap, GAP full at {d['cap_gap']}, Music seminar over capacity",
         "Book larger rooms or repeat sessions for these formats"],
        ["3", "Redesign or cut socials",
         f"Board Game Night fell {d['bg1']} to {d['bg2']} (-{d['bg_drop']:.0f}%); all socials total {d['socials']}",
         "Redesign the format before any repeat, or drop it"],
        ["4", "Book outside speakers, pitch partners for coverage",
         f"Industry Talk rose {d['it1']} to {d['it2']} (+{d['it_gain']:.0f}%) with an outside speaker; {d['n_ext']} of {d['n_events']} events got external coverage, all partner-run",
         "Keep an outside speaker on every talk"],
        ["5", "Measure every event",
         f"{d['n_norec']} of {d['n_events']} events have no count; Finomics is 200+; Research Competition is sign-ups only",
         "Record one attendance figure per event, same method"],
    ]
    fmt = {(r, 1): dict(bold=True) for r in range(1, 6)}
    K.table(sl, 0.6, 1.75, 12.1, [0.5, 2.9, 5.1, 3.6], rows, rowh=0.74, size=14, fmt=fmt)
    K.sowhat(sl, "So what: put 2027 effort where 2026 attendance was highest, and count every event so the next review rests on full figures.")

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
