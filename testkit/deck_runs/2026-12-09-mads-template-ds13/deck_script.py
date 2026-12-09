import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # Page 1 of 7 - executive summary. Every number copied from the facts (Report 1.docx).
    sl = K.frame(prs,
                 "Fund capped professional and partner formats, cap social nights, and capture spend per event before any budget is moved",
                 "Source: MADS event log 2025-26 (Report 1.docx); whos-in.app, Event Attendance Statistics 2026, 01 Apr 2026; lefmarketing.com, 05 Nov 2026",
                 1, 7)

    # ---- the ask, stated once, at the top of the body ----
    K.rect(sl, 0.92, 1.55, 11.5, 0.62, K.ACC)
    K.tb(sl, 1.05, 1.60, 11.25, 0.52,
         [[("Ask: ", True, K.WHITE),
           ("fund capped professional and partner formats, cap social nights, and capture spend per event before any budget is moved", False, K.WHITE)]],
         size=14, anchor='m')

    # ---- the four arguments, each with its number ----
    K.bullets(sl, 0.92, 2.35, 6.55, 3.55, [
        "Capped professional and interdisciplinary events drew 40 to 93 and filled or beat capacity: GAP 40, Curve Stitching 50, Alumni Dinner 50, Industry Talk #1 60, Industry Talk #2 70, Mathematics of Music 93",
        "Social nights drew 15, about 35 and 20 on the same student base, so the visible constraint is format and room size, not awareness, which the data does not test",
        "MADS reached 3,500+ through Beltone's AI Hackathon and 200+ through the SOA symposium, against a ceiling of 93 on its own events",
        "The research competition converted 85 sign-ups into 14 participants, an 84% loss, the worst funnel in the portfolio",
    ], size=13, head="What the year's attendance shows")

    # ---- the three decisions the department is being asked to take ----
    K.kpi_cards(sl, 7.75, 2.35, 4.67, [
        ("40 to 93", "Capped professional and interdisciplinary events", "all filled or beat capacity"),
        ("15 to 35", "Uncapped social nights", "same student base, no cap"),
        ("84%", "Sign-up to participation loss", "85 signed up, 14 participated"),
    ], h=1.12)

    K.tb(sl, 7.75, 5.95, 4.67, 0.55,
         [[("No spend or satisfaction figure exists for any event, so the reallocation is a judgement call until a one-page cost-per-attendee return is filed.", False, K.NAVY)]],
         size=11)

    K.sowhat(sl, "So what: fund the capped professional and partner formats, cap social nights, and make a cost-per-attendee return a precondition for moving any budget.")

def slide_02(prs, F):
    sl = K.frame(prs, "Partner events put MADS in front of 3,500+ students, 38x our own best of 93, so own events are depth and partner events are scale",
                 "Source: MADS event report, 2026 (Beltone AI Hackathon 2nd edition; SOA regional symposium; Mathematics of Music seminar). Multiples are arithmetic on the report: 3,500 / 93 = 38x; 200 / 93 = 2.2x.", 2, 7)

    # ---- exhibit: reach by channel, horizontal bars, accent on the partner channel ----
    cats = ["Beltone AI Hackathon", "SOA regional symposium", "MADS best own event"]
    vals = [3500, 200, 93]
    K.chart(sl, 0.4, 1.45, 7.4, 4.5, cats, [("Students reached", vals)],
            colors=[K.ACC, K.ACC, K.GREY], fmt='#,##0', labels=True, horizontal=True)

    # ---- supporting evidence ----
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Beltone AI Hackathon 2nd edition: 3,500+ students attended; MADS supported the organisation without official involvement, so the audience was Beltone's (MADS event report, 2026)",
        "SOA regional symposium at the Nile Ritz-Carlton: over 200 attended; MADS ushered (MADS event report, 2026)",
        "MADS's own best-attended event was the Mathematics of Music seminar at 93, slightly over its 90 capacity (MADS event report, 2026)",
        "3,500 / 93 = 38x and 200 / 93 = 2.2x, both arithmetic on the report's attendance figures",
        "Risk: the reach rests on an external host, so if Beltone withdraws the channel reverts to MADS's 93 ceiling (MADS event report, 2026)",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: treat partner events as the scale channel and own events as the depth channel; qualify a second and third partner before the autumn term.")

def slide_03(prs, F):
    # ---- figures (literals from the facts; no F keys) ----
    capped = [("Music seminar", 93), ("Industry Talk #2", 70), ("Industry Talk #1", 60),
              ("Curve Stitching", 50), ("Alumni Dinner", 50), ("GAP workshop", 40)]
    social = [("Board Game Night #1", 35), ("CineMADS", 25),
              ("Study Cafe", 20), ("Board Game Night #2", 15)]
    cap_avg = round(sum(v for _, v in capped) / len(capped))   # 63
    soc_avg = round(sum(v for _, v in social) / len(social))   # 23
    gap = round(cap_avg / soc_avg, 1)                           # 2.7x

    sl = K.frame(prs,
                 "Capped professional events filled to capacity (63 avg) while uncapped social nights under-filled (23 avg); format and room size are the visible constraint, awareness is untested",
                 "Source: MADS event report, 2026 (attendance per event). Averages are arithmetic means of the listed events.",
                 3, 7)

    # ---- exhibit: one column chart, capped vs social, accent on capped ----
    K.tb(sl, 0.92, 1.40, 11.5, 0.3,
         ["Attendance per event, capped professional formats (orange) against uncapped social nights (grey)"],
         size=12, color=K.GREY)

    cats = [n for n, _ in capped] + [n for n, _ in social]
    vals = [v for _, v in capped] + [v for _, v in social]
    colors = [K.ACC] * len(capped) + [K.MG] * len(social)
    K.chart(sl, 0.92, 1.76, 11.5, 3.05, cats, [("Attendees", vals)],
            colors=colors, fmt='0', legend=False, point_colors=colors, labels=True)

    # group averages and gap drawn as labelled deltas under the chart
    K.tb(sl, 0.92, 4.88, 5.6, 0.3,
         [[("Capped professional average: ", True, K.NAVY), ("63", True, K.ACC),
           ("  (93, 70, 60, 50, 50, 40)", False, K.GREY)]], size=12)
    K.tb(sl, 6.82, 4.88, 5.6, 0.3,
         [[("Social night average: ", True, K.NAVY), ("23", True, K.ACC),
           ("  (~35, 25, 20, 15)", False, K.GREY)]], size=12)
    K.tb(sl, 0.92, 5.18, 11.5, 0.3,
         [[("Group gap: ", True, K.NAVY), ("2.7x", True, K.ACC),
           ("  (63 vs 23, same student base)", False, K.GREY)]], size=12)

    # ---- evidence below the exhibit ----
    K.bullets(sl, 0.92, 5.52, 11.5, 0.55, [
        "Every capped event hit or beat its ceiling: the Mathematics of Music seminar drew 93 against a 90-seat room, the single best-attended MADS event of the year",
        "The four uncapped social nights drew 15 to 35, so the gap is not a topic gap: the same students filled the capped rooms",
        "Awareness is untested: MADS reports attendance only, with no reach or marketing-spend data, so a marketing explanation cannot be ruled out",
    ], size=11)

    K.sowhat(sl, "So what: set an explicit capacity target for every event and treat room size as the lever, then test awareness with a reach measure before crediting format alone.")

def slide_04(prs, F):
    sl = K.frame(prs, "The research competition lost 84% of sign-ups before participation, and the current cycle's 85 sign-ups are untested",
                 "Source: MADS event report, research competition, 2026 (Report 1.docx); 84% = 1 - 14/85", 4, 7)

    # ---- funnel exhibit (left): three stages, widths proportional to the count ----
    x, y, w = 0.92, 1.72, 6.55
    stages = [
        ("Signed up", 85, "85 students signed up for the research competition"),
        ("Participated", 14, "Only 14 participated, an 84% drop from sign-up"),
        ("Attended finals", 40, "40 attended the final presentations in Spring 2026"),
    ]
    maxv = 85.0
    bar_h = 0.60
    gap = 0.46
    top = y + 0.42
    for i, (lab, val, note) in enumerate(stages):
        yy = top + i * (bar_h + gap)
        bw = w * (val / maxv)
        fill = K.ACC if i == 1 else K.NAVY
        K.rect(sl, x, yy, bw, bar_h, fill)
        K.tb(sl, x + 0.14, yy + 0.05, bw - 0.28, bar_h - 0.10,
             [[(lab + "  ", True, K.WHITE), (str(val), True, K.WHITE)]],
             size=14, color=K.WHITE, anchor='m')
        K.tb(sl, x + bw + 0.14, yy + 0.05, w - bw - 0.14, bar_h - 0.10,
             [note], size=11, color=K.GREY, anchor='m')

    # drop annotation between stage 1 and 2
    K.tb(sl, x, top + bar_h + 0.02, w, 0.34,
         [[("84% loss from sign-up to participation", True, K.ACC)]],
         size=13, color=K.ACC, anchor='m')

    # ---- evidence bullets (right) ----
    K.bullets(sl, 7.85, 1.72, 4.55, 4.15, [
        "85 students signed up for the research competition, the largest sign-up pool of any MADS event this year",
        "Only 14 participated, an 84% drop from sign-up, the worst conversion in the portfolio",
        "40 attended the final presentations in Spring 2026, a separate measure from the 14 participants",
        "The competition runs a long Spring 2026 runway with no interim milestone, letting sign-ups decay",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: keep and fund the competition, but add a midpoint deliverable and milestone check-ins to convert the 85 sign-ups into participants before the Spring 2026 presentations.")

def slide_05(prs, F):
    sl = K.frame(prs, "Board Game Night #2 drew 15, 57% below #1, a timing hypothesis that needs the event dates to confirm",
                 "Source: MADS event report, Board Game Night #1 and #2; whos-in.app, Event Attendance Statistics 2026, 1 Apr 2026; doorlist.app, Low Attendance? Fix Event Timing Conflicts, 6 Nov 2025", 5, 7)

    # ---- Exhibit: the two nights, with the drop labelled ----
    K.chart(sl, 0.92, 1.95, 6.6, 3.9, ["Board Game Night #1", "Board Game Night #2"],
            [("Attendees", [35, 15])], colors=[K.ACC, K.GREY], fmt='0', labels=True)
    K.tb(sl, 0.92, 1.55, 6.6, 0.35, ["Attendees per night, same format, same student base"], size=12, color=K.GREY)
    K.tb(sl, 0.92, 5.85, 6.6, 0.3, ["Drop of 20 attendees, 57% below night #1"], size=12, color=K.ACC, bold=True)

    # ---- Evidence beside the exhibit ----
    K.bullets(sl, 7.85, 1.95, 4.55, 3.9, [
        "Night #1 drew ~35 and night #2 drew 15, a 57% fall on an unchanged format and audience",
        "Hypothesis 1: December shows the sharpest attendance decline of the year, but the dates of both nights are not in the data, so this is untested",
        "Hypothesis 2: exam-week clashes can cut attendance 40-60%, a second explanation the data cannot separate",
        "Mid-week, Tuesday to Thursday, is the strongest window with Wednesday a consistent peak, which supports testing social nights in peak weeks",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: do not cut the social format on one bad night; move it to a mid-week slot in the March-May or September-November peak and record the date, then re-test.")

def slide_06(prs, F):
    sl = K.frame(prs, "The 3,500-reach channel lives outside MADS, so institutionalise partner events or the ceiling reverts to 93",
                 "Source: MADS event report 2025-26 (Beltone AI Hackathon 2nd edition, SOA Regional Symposium, Mathematics of Music Seminar, Board Game Nights); lefmarketing.com, 5 Nov 2026", 6, 7)

    K.tb(sl, 0.92, 1.38, 11.5, 0.3,
         ["Three risks sit between the recommendation and the 3,500-reach channel; each carries a named mitigation and a trigger to act"],
         size=12, color=K.GREY)

    rows = [
        ["Risk", "What it costs MADS", "Mitigation", "Trigger to act"],
        ["Partner withdrawal",
         "3,500+ reach rests on Beltone; without it the ceiling reverts to 93",
         "Qualify a second and third partner before the autumn term",
         "No signed second partner by the autumn term"],
        ["Social-cut backlash",
         "Social nights drew 15, ~35 and 20 and may feed membership",
         "Keep one low-commitment social night per term and track membership conversion",
         "Social attendance below 20 for two terms"],
        ["No cost data",
         "No spend or satisfaction figure exists for any event, so formats cannot be ranked on efficiency",
         "One-page cost-per-attendee and satisfaction return per event, a precondition for the reallocation",
         "Any event without a return at term end"],
    ]
    K.table(sl, 0.92, 1.74, 11.5, [2.3, 3.4, 3.4, 2.4], rows, rowh=0.86, size=12,
            fmt={(1, 0): dict(bold=True, color=K.NAVY), (2, 0): dict(bold=True, color=K.NAVY),
                 (3, 0): dict(bold=True, color=K.NAVY)})

    K.bullets(sl, 0.92, 4.62, 7.4, 1.40, [
        "Base case: reallocate two of four social nights to capped professional formats; downside: partner withdrawal reverts reach to MADS's own 93 ceiling (MADS event report 2025-26)",
        "The 3,500+ figure is Beltone's audience, not MADS's: MADS supported the AI Hackathon without official involvement, so the channel is borrowed, not owned",
        "The 200+ SOA Regional Symposium reach is the same borrowed pattern, so a second and third partner is the only way to hold the channel",
        "The 93-attendee Mathematics of Music Seminar is MADS's own best, so it is the ceiling the deck reverts to if the partner channel lapses",
    ], size=12, head="What the matrix means")

    K.kpi_cards(sl, 8.55, 4.62, 3.87, [
        ("3,500+", "Partner-event reach", "Beltone AI Hackathon, 2nd edition"),
        ("93", "MADS's own ceiling", "Mathematics of Music Seminar"),
    ], h=1.05)

    K.sowhat(sl, "So what: institutionalise two to three partner events a year and qualify a second and third partner before the autumn term, or the 3,500-reach channel disappears and MADS is left with its own 93-attendee ceiling.")

def slide_07(prs, F):
    sl = K.frame(prs, "Fund capped professional and partner events, pilot the research competition funnel, and test social-night timing",
                 "Source: MADS event log 2025-26 (Report 1.docx); whos-in.app Event Attendance Statistics 2026, 1 Apr 2026; doorlist.app, 6 Nov 2025", 7, 7)

    acts = [
        ("1", "Fund the research competition and add a midpoint deliverable",
         "85 signed up, 14 participated, 40 attended the finals: one interim submission converts sign-ups into participants.",
         "Owner: academics team", "Gate: participation above 20"),
        ("2", "Move two of the four social nights to capped professional formats",
         "Capped professional events averaged 63 (93, 70, 60, 50, 50, 40); social nights averaged 23 (~35, 20, 15).",
         "Owner: MADS president", "Gate: re-rank on cost per attendee at term end"),
        ("3", "Institutionalise two to three partner events a year",
         "Partner events reached 3,500+ and 200+; MADS's own best was 93, so qualify a second and third partner before the autumn term.",
         "Owner: MADS president", "Gate: two partners confirmed"),
        ("4", "Test social formats in mid-week peak windows",
         "Run social nights Tuesday to Thursday in March-May and September-November, away from December and exam weeks.",
         "Owner: events team", "Gate: turnout above the 23 social average"),
        ("5", "Require a one-page cost-per-attendee and satisfaction return per event",
         "MADS reports attendance only, so the reallocation is a judgement call until spend per event is captured.",
         "Owner: treasurer", "Gate: return filed before allocation"),
    ]

    y = 1.42
    for num, head, detail, owner, gate in acts:
        K.rect(sl, 0.40, y, 12.53, 0.86, K.LG)
        K.badge(sl, 0.52, y + 0.20, num)
        K.tb(sl, 1.05, y + 0.06, 7.35, 0.28, [[(head, True, K.NAVY)]], size=14)
        K.tb(sl, 1.05, y + 0.36, 7.35, 0.44, [detail], size=12, color=K.GREY)
        K.tb(sl, 8.60, y + 0.06, 4.20, 0.26, [[(owner, True, K.ACC)]], size=12)
        K.tb(sl, 8.60, y + 0.34, 4.20, 0.44, [gate], size=11, color=K.NAVY)
        y += 0.94

    K.sowhat(sl, "So what: approve the three funding moves now, make the social-night shift conditional on the cost-per-attendee return, and re-rank the portfolio at the end of the autumn 2027 term.")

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
try:
    K.finalize(prs)
except Exception:
    traceback.print_exc(file=sys.stderr)
prs.save(os.environ['DECK_OUT'])
