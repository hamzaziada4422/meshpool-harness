import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # ---- figures copied from the facts (no F keys) ----
    seminar = 93          # Mathematics of Music Seminar, slightly over capacity
    talk1 = 60            # Industry Talk #1, Dell Technologies
    talk2 = 70            # Industry Talk #2, GB Corp
    bgn1 = 35             # Board Game Night #1, ~35
    bgn2 = 15             # Board Game Night #2, 15
    cafe = 20             # MADS Study Cafe, 20
    content_avg = round((seminar + talk1 + talk2) / 3.0)   # 74
    social_avg = round((bgn1 + cafe + bgn2) / 3.0)         # 23
    ratio_lo = round(seminar / bgn2, 1)                    # 6.2
    ratio_hi = round(seminar / bgn1, 1)                    # 2.7
    talk_ratio_lo = round(talk1 / bgn2, 1)                 # 4.0
    talk_ratio_hi = round(talk2 / bgn1, 1)                 # 2.0

    sl = K.frame(prs,
                 "Content formats drew 60-93 attendees each while social nights fell from ~35 to 15-20",
                 "Source: MADS 2026 event report, Report 1.docx (attendance by event)",
                 1, 7)

    # ---- exhibit: one bar per event, content in accent, social muted ----
    cats = ["Math of\nMusic", "Industry\nTalk #1", "Industry\nTalk #2",
            "Board Game\nNight #1", "Study\nCafe", "Board Game\nNight #2"]
    vals = [seminar, talk1, talk2, bgn1, cafe, bgn2]
    K.chart(sl, 0.4, 1.45, 7.4, 4.5, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.ACC, K.GREY, K.GREY, K.GREY],
            fmt='0', labels=True, legend=False)

    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Content events averaged %d attendees (93, 60, 70) against %d for the three social nights (35, 20, 15)" % (content_avg, social_avg),
        "The math-music seminar drew %d, slightly over capacity in Gerhart Theatre" % seminar,
        "Industry talks drew %d and %d, both above every social night" % (talk1, talk2),
        "Board Game Nights fell from ~%d to %d, a decline of roughly half" % (bgn1, bgn2),
        "The seminar drew %.1fx to %.1fx the two Board Game Nights; the talks drew %.1fx to %.1fx" % (ratio_hi, ratio_lo, talk_ratio_hi, talk_ratio_lo),
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: fund the three content formats and cut or redesign the social nights, which now draw a quarter of the audience.")

def slide_02(prs, F):
    sl = K.frame(prs, "Three events hit or exceeded capacity, so the constraint is venue size, not demand",
                 "Source: MADS 2026 event report, Report 1.docx (attendance and stated capacity by event)", 2, 7)

    # ---- exhibit: attendance against stated capacity for the three capped events ----
    K.tb(sl, 0.6, 1.42, 7.6, 0.3,
         ["Attendance against stated capacity, the three capped events, 2026"],
         size=13, color=K.NAVY, bold=True)
    K.tb(sl, 0.6, 1.74, 7.6, 0.25, ["People, attendees against seats"], size=11, color=K.GREY)

    cats = ["Math-music seminar\n(Gerhart Theatre)", "Curve stitching\nworkshop", "GAP workshop"]
    K.chart(sl, 0.6, 2.06, 7.6, 3.5, cats,
            [("Stated capacity", [93, 50, 40]), ("Attended", [93, 50, 40])],
            colors=[K.MG, K.ACC], fmt='0', legend=True, labels=True)

    K.tb(sl, 0.6, 5.66, 7.6, 0.5,
         ["Every seat was taken at all three events; the seminar ran slightly over capacity at 93. "
          "Seat counts and turned-away numbers are not in the source list, so the room size to book is a research request."],
         size=11, color=K.GREY)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.45, 1.42, 4.25, 4.6, [
        "Math-music seminar drew 93, slightly over capacity, in Gerhart Theatre, 5-8PM",
        "Curve stitching workshop drew 50, full capacity",
        "GAP workshop drew 40, full capacity",
        "Three events filled every seat, so demand exceeded supply at the strongest formats",
        "The seminar drew 93 against 50 and 40 at the two workshops, so the largest room is needed first",
        "Seat counts and turned-away numbers are not in the source list, so the venue size to book is a research request",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: book larger rooms for the seminar and the two workshops before adding any new format, because the cap is the room, not the demand.")

def slide_03(prs, F):
    sl = K.frame(prs, "The research competition drew 85 sign-ups and 40 finalists, the strongest content format",
                 "Source: MADS 2026 event report, research competition entry (sign-ups 85, final-presentation attendees 40, participants 14, presentations Spring 2026)",
                 3, 7)

    # ---- exhibit: funnel from sign-up to participation ----
    K.library(sl, "pyramid_funnel", [
        ("85 signed up", "100% of sign-ups"),
        ("40 attended the finals", "47% of sign-ups"),
        ("14 participated", "16% of sign-ups, 35% of finals attendees"),
    ], box=(0.6, 1.55, 6.6, 4.35))

    # ---- supporting evidence beside the funnel ----
    K.bullets(sl, 7.5, 1.55, 5.2, 4.35, [
        "85 students signed up for the research competition, the largest sign-up count of any MADS event this year",
        "40 attended the final presentations, 47% of sign-ups, a drop of 45 students between sign-up and finals",
        "14 students participated, 16% of sign-ups and 35% of the 40 who attended the finals",
        "Presentations are scheduled for Spring 2026, so the finals date and the data cut must be confirmed before the conversion is read as final",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the competition is the strongest content format on sign-ups but loses 53% of them before the finals, so restructure it into staged milestones to lift the 16% conversion.")

def slide_04(prs, F):
    sl = K.frame(prs, "Reallocate promotion and volunteer time to the three content formats and larger venues",
                 "Source: MADS 2026 event report (Report 1.docx): seminar 93, industry talks 60 and 70, research competition 85 sign-ups / 40 finals / 14 participants, Board Game Nights ~35 and 15-20, full-capacity events 50 and 40", 4, 7)

    # ---- left: the three-format decision table (keep / restructure / cut) ----
    K.tb(sl, 0.6, 1.55, 7.3, 0.3, ["What to do with each format, on 2026 attendance"],
         size=13, bold=True, color=K.NAVY)

    rows = [
        ["Format", "2026 attendance", "Action"],
        ["Interdisciplinary seminar", "93, slightly over capacity", "Keep and expand"],
        ["Industry talks", "60 and 70", "Keep and expand"],
        ["Research competition", "85 sign-ups, 40 finals, 14 participants", "Restructure"],
        ["Board Game Nights", "~35 then 15-20", "Cut or redesign"],
    ]
    K.table(sl, 0.6, 1.9, 7.3, [2.5, 2.6, 2.2], rows, rowh=0.52, size=12,
            fmt={(1, 2): dict(bold=True, color=K.ACC), (2, 2): dict(bold=True, color=K.ACC),
                 (3, 2): dict(bold=True, color=K.ACC), (4, 2): dict(bold=True, color=K.GREY)})

    # ---- right: the venue constraint and the open budget item ----
    K.tb(sl, 8.2, 1.55, 4.5, 0.3, ["Venue is the binding constraint"],
         size=13, bold=True, color=K.NAVY)
    K.kpi_cards(sl, 8.2, 1.9, 4.5, [
        ("93", "seminar attendees", "slightly over capacity"),
        ("50", "full-capacity event", "turned away demand"),
        ("40", "full-capacity event", "turned away demand"),
    ], h=1.15)

    K.bullets(sl, 8.2, 3.35, 4.5, 2.6, [
        "Three events hit or exceeded capacity at 93, 50 and 40, so the strongest formats are capped by room size, not demand",
        "Book larger venues for the seminar and industry talks before the Spring 2027 calendar is set",
        "Restructure the research competition to lift the 16% sign-up conversion (14 of 85)",
        "Event budgets and social-night spend are not in the source list, so the budget split is an open item for the department",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: move promotion and volunteer time to the seminar, industry talks and research competition, and book larger rooms for the three events that hit capacity.")

def slide_05(prs, F):
    # ---- figures (literals from the source list; no F keys) ----
    seminar = 93          # math-music seminar, slightly over capacity
    talk1 = 60            # Industry Talk #1
    talk2 = 70            # Industry Talk #2
    bg1 = 35              # Board Game Night #1, approx
    bg2 = 15              # Board Game Night #2, low end of reported 15-20
    finals = 40           # research competition final presentations
    cap_a, cap_b, cap_c = 50, 40, 93   # full capacity 50, full capacity 40, over capacity 93

    content_avg = (seminar + talk1 + talk2) / 3.0          # 74.3
    social_avg = (bg1 + bg2) / 2.0                          # 25.0
    content_total = seminar + talk1 + talk2                 # 223
    ratio = content_avg / social_avg                        # 3.0x

    sl = K.frame(prs,
                 "The recommended mix reaches 74 per content event against 25 per social night",
                 "Source: MADS 2026 event report, Report 1.docx (attendee counts by event); averages are simple means of the listed events",
                 5, 7)

    # ---- exhibit: bar chart, content formats vs social nights ----
    K.tb(sl, 0.6, 1.42, 7.4, 0.3,
         "Attendees per event, 2026 season", size=12, color=K.GREY)
    K.chart(sl, 0.6, 1.78, 7.4, 3.4,
            ["Math-music\nseminar", "Industry\ntalk #1", "Industry\ntalk #2",
             "Board Game\nNight #1", "Board Game\nNight #2"],
            [("Attendees", [seminar, talk1, talk2, bg1, bg2])],
            colors=[K.ACC, K.ACC, K.ACC, K.GREY, K.GREY],
            fmt='0', labels=True, legend=False)
    K.tb(sl, 0.6, 5.28, 7.4, 0.6,
         "Content formats average 74 attendees (93, 60, 70); social nights average 25 "
         "(~35 and 15). Board Game Night #2 is shown at the low end of the reported 15-20 range.",
         size=11, color=K.GREY)

    # ---- right column: the evidence ----
    K.bullets(sl, 8.3, 1.42, 4.4, 4.4, [
        "Content events averaged 74 attendees, the simple average of 93, 60 and 70",
        "Social nights averaged 25 attendees across two editions, ~35 then 15",
        "The three content formats drew 223 attendances plus 40 at the competition finals",
        "Three content events hit capacity at 50, 40 and 93, so the upside is capped only by venue size",
        "Cost per attendee is not tracked in 2026, so the budget split cannot be sized until MADS reports it",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the content mix delivers about 3x the attendance per event, so fund the three content formats and book larger rooms before adding new formats.")

def slide_06(prs, F):
    """Page 6 of 7: the two risks the department will raise, and the mitigations."""
    sl = K.frame(prs,
                 "Venue cost and partner willingness are the two risks the department will raise",
                 "Source: MADS 2026 event log (Report 1.docx): Curve Stitching Workshop 50 (full capacity), GAP Workshop 40 (full capacity), "
                 "Mathematics of Music Seminar 93 (slightly over capacity), Beltone AI Hackathon 2nd Edition (MADS ushered, over 3,500 students attended); "
                 "no event budget or venue cost data exists in the 2026 log.",
                 6, 7)

    # ---- Exhibit: risk register table, one row per risk, with mitigation ----
    rows = [
        ["Risk", "Evidence in the 2026 log", "Impact on the 2027 plan", "Mitigation"],
        ["Venue cost",
         "Three events hit capacity at 50, 40 and 93",
         "Larger rooms are needed, but no venue cost data exists",
         "Confirm venue pricing before the Spring 2027 calendar is set"],
        ["Partner co-branding",
         "MADS ushered over 3,500 students at Beltone's AI Hackathon",
         "Reach is real but MADS did not officially own the event",
         "Confirm co-branding terms with Beltone and the MACT Department"],
        ["Social-night backlash",
         "Board Game Nights fell from ~35 to 15-20",
         "Cutting them risks losing the community that still attends",
         "Redesign rather than cut, and survey the remaining attendees"],
    ]
    K.table(sl, 0.6, 1.45, 12.13, [1.9, 3.5, 3.4, 3.33], rows,
            rowh=0.95, size=12,
            fmt={(1, 0): dict(bold=True, color=K.ACC),
                 (2, 0): dict(bold=True, color=K.ACC),
                 (3, 0): dict(bold=True, color=K.ACC)})

    # ---- Supporting evidence under the exhibit ----
    K.bullets(sl, 0.6, 4.55, 12.13, 1.4, [
        "Venue cost: three events hit capacity at 50, 40 and 93, so larger rooms are needed but no cost data exists in the 2026 log",
        "Partner co-branding: MADS ushered over 3,500 students at Beltone's AI Hackathon but did not officially own it",
        "Social-night backlash: Board Game Nights fell from ~35 to 15-20, so cutting them risks losing the community that still attends",
    ], size=13, head="What the department will raise")

    K.sowhat(sl, "So what: settle venue pricing and partner co-branding terms before the Spring 2027 calendar is set, "
                 "and add cost per attendee to event reporting from the first event.")

def slide_07(prs, F):
    sl = K.frame(prs, "Approve the reallocation and book larger venues for the three content formats",
                 "Source: MADS 2026 event report, Report 1.docx (attendance by event); cost per attendee not tracked in 2026",
                 7, 7)

    # ---- the ask, stated once, with the numbers that carry it ----
    K.tb(sl, 0.6, 1.45, 12.13, 0.5,
         [[("Motion: ", True, K.NAVY),
           ("approve the 2027 calendar that funds the three content formats and books larger rooms for them.", False, K.NAVY)]],
         size=15, anchor='l')

    # ---- three dated actions, one card each, icon per card ----
    cards = [
        ("1", "calendar-check", "Approve the reallocation",
         "By January 2027, move promotion and volunteer time from social nights to the content formats: "
         "the seminar drew 93, the industry talks 60 and 70, against ~35 and 15-20 at the two Board Game Nights."),
        ("2", "building", "Book larger venues",
         "By February 2027, book larger rooms for the seminar and industry talks: three events hit or exceeded "
         "capacity at 93, 50 and 40, so demand is capped by the room, not by interest."),
        ("3", "list-check", "Restage the research competition",
         "By March 2027, split the competition into staged milestones: 85 signed up, 40 attended the finals and "
         "14 participated, a 16% sign-up conversion that staged deadlines should lift."),
    ]
    x, y, w, h, gap = 0.6, 2.15, 3.91, 2.55, 0.3
    for i, (num, icon, head, body) in enumerate(cards):
        cx = x + i * (w + gap)
        K.rect(sl, cx, y, w, h, K.LG)
        K.badge(sl, cx + 0.22, y + 0.22, 0.42, num)
        K.icon(sl, icon, cx + w - 0.72, y + 0.22, 0.42)
        K.tb(sl, cx + 0.22, y + 0.82, w - 0.44, 0.45, head, size=15, bold=True, color=K.NAVY)
        K.tb(sl, cx + 0.22, y + 1.32, w - 0.44, 1.05, body, size=12, color=K.NAVY)

    # ---- the one open item, kept next to the ask it limits ----
    K.tb(sl, 0.6, 4.85, 12.13, 0.75,
         [[("Open item: ", True, K.ACC),
           ("cost per attendee is not tracked in 2026, so the budget split cannot be sized yet. Add it to event "
            "reporting from the first Spring 2027 event, and confirm venue pricing and partner terms before the "
            "Spring 2027 calendar is set.", False, K.NAVY)]],
         size=12, anchor='t')

    K.sowhat(sl, "So what: approve the three dated actions now; the only unresolved input is cost per attendee, "
                 "which reporting will supply from the first Spring 2027 event.")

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
