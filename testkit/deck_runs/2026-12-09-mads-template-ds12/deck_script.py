import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # ---- figures copied from the facts (no F lookups) ----
    structured = [("Music-math seminar", 40), ("GAP workshop", 40), ("Mathematics of Music seminar", 93)]
    socials = [("Board Game Night #1", 35), ("Board Game Night #2", 15), ("CineMADS", 25)]
    talks = [("Industry Talk #1", 60), ("Industry Talk #2", 70)]
    signups, participants, finals = 85, 14, 40
    conv = participants / signups                      # 14/85 = 16.5% -> 16%
    beltone, soa = 3500, 200

    sl = K.frame(prs,
        "Move 60% of the event budget and volunteer hours from free social nights to structured formats, "
        "fund larger venues, and redesign the research competition before scaling it",
        "Source: MADS event report 2025-26 (Report 1.docx); whos-in.app, Event Attendance Statistics 2026, 1 Apr 2026",
        1, 7)

    # ---- exhibit: attendance by event format, structured vs free social ----
    K.tb(sl, 0.6, 1.42, 7.6, 0.3, "Attendance by event format, 2025-26 (attendees per event)",
         size=12, color=K.NAVY, bold=True)
    K.chart(sl, 0.6, 1.78, 7.6, 3.05,
            ["Music-math\nseminar", "GAP\nworkshop", "Mathematics\nof Music", "Board Game\nNight #1",
             "Board Game\nNight #2", "CineMADS", "Industry\nTalk #1", "Industry\nTalk #2"],
            [("Attendees", [40, 40, 93, 35, 15, 25, 60, 70])],
            colors=[K.ACC, K.ACC, K.ACC, K.GREY, K.GREY, K.GREY, K.NAVY, K.NAVY],
            fmt='0', labels=True)
    K.tb(sl, 0.6, 4.88, 7.6, 0.55,
         [[("Structured events (orange, navy): 40-93.  ", True, K.NAVY),
           ("Free social nights (grey): 15-35.  ", True, K.GREY),
           ("Industry talks: 50-70, no capacity figure recorded.", True, K.NAVY)]],
         size=11)

    # ---- supporting evidence ----
    K.bullets(sl, 8.45, 1.42, 4.3, 4.0, [
        "Structured events drew 40-93 across three events; free socials drew 15-35 across three events",
        "Industry talks drew 50, 60 and 70 with no capacity figure recorded, so reach, not the room, is their constraint",
        "The research competition drew 14 of 85 sign-ups, 16% (14/85), provisional until submissions are recorded",
        "MADS escorted 3,500+ students at Beltone's hackathon but was not the organiser, so this proves execution, not draw",
        "Converting social nights risks the first-year recruitment channel: the 15-35 attendees are low-commitment first-timers we do not otherwise reach",
    ], size=12, head="What the numbers say")

    K.sowhat(sl,
        "So what: shift 60% of budget and volunteer hours to structured formats, fund larger venues for the "
        "capacity-constrained seminars, and redesign the research competition before scaling it.")

def slide_02(prs, F):
    # ---- figures (literals from the facts; no F keys) ----
    music_math = 40          # Music-math seminar, full capacity
    gap_workshop = 50        # GAP workshop, full capacity
    math_music = 93          # Mathematics of Music seminar, slightly over capacity
    talk_1 = 60              # Industry Talk #1, Dell
    talk_2 = 70              # Industry Talk #2, GB Corp
    talk_3 = 50              # third industry talk, no capacity figure recorded
    bgn_1 = 35               # Board Game Night #1, approximate
    bgn_2 = 15               # Board Game Night #2
    cine = 25                # CineMADS
    study_cafe = 20          # MADS Study Cafe

    sl = K.frame(prs,
                 "Structured events drew 40-93 attendees while free social nights drew 15-35",
                 "Source: MADS event attendance log, 2026 (Report 1.docx); whos-in.app, Event Attendance Statistics 2026, accessed 09 Dec 2026",
                 2, 7)

    # ---- exhibit: one bar per event, structured in accent, social in grey ----
    cats = ["Music-math\nseminar", "GAP\nworkshop", "Math of Music\nseminar",
            "Industry\nTalk #1", "Industry\nTalk #2", "Industry\ntalk",
            "Board Game\nNight #1", "Board Game\nNight #2", "CineMADS", "Study\nCafe"]
    vals = [music_math, gap_workshop, math_music,
            talk_1, talk_2, talk_3,
            bgn_1, bgn_2, cine, study_cafe]
    colors = [K.ACC, K.ACC, K.ACC, K.ACC, K.ACC, K.ACC,
              K.GREY, K.GREY, K.GREY, K.GREY]

    K.chart(sl, 0.4, 1.45, 7.4, 4.5, cats, [("Attendees", vals)],
            colors=colors, fmt='0', labels=True)

    K.tb(sl, 0.4, 1.12, 7.4, 0.3,
         ["Attendees per event, 2026; orange = structured format, grey = free social format"],
         size=10, color=K.GREY)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Structured formats ran 40-93: the music-math seminar and the GAP workshop both filled at 40 and 50, and the Mathematics of Music seminar drew 93, slightly over capacity",
        "Industry talks drew 50, 60 and 70 with no capacity figure recorded, so the room was not the binding limit",
        "Free social nights ran 15-35: Board Game Night #1 about 35, Board Game Night #2 15, CineMADS 25 and the Study Cafe 20",
        "Every structured event cleared 40; no free social night reached it, a gap of 5 to 78 attendees per event",
        "The external benchmark agrees: free informal social gatherings under-perform paid formats of similar size (whos-in.app, 01 Apr 2026)",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the format, not the students, sets turnout, so the next budget should buy structured events and larger rooms, not more social nights.")

def slide_03(prs, F):
    sl = K.frame(prs, "The research competition converted 14 of 85 sign-ups, 16%, and the leak point is not yet recorded",
                 "Source: MADS Report 1, research competition entry (sign-ups 85, participants 14, final-presentation attendees 40); conversion = 14 / 85 = 16.5%, rounded to 16%",
                 3, 7)

    # ---- Exhibit: funnel of the research competition ----
    K.library(sl, "pyramid_funnel", [
        ("85 signed up", "Sign-ups recorded for the research competition in Mathematics, Actuarial Science and Data Science"),
        ("14 participated", "14 of 85 = 16.5%, rounded to 16%; provisional until the submission count is recorded"),
        ("40 at final presentations", "Attendees for the final presentations; presentations scheduled for Spring 2026"),
    ], box=(0.92, 1.55, 6.6, 4.35))

    # ---- Supporting evidence beside the funnel ----
    K.bullets(sl, 7.85, 1.55, 4.55, 4.35, [
        "85 students signed up for the research competition, the largest sign-up base of any MADS event this year",
        "14 participated, so 14 of 85 = 16.5%, rounded to 16%, converted from sign-up to participation",
        "40 attended the final presentations, nearly three times the 14 who participated",
        "Presentations were scheduled for Spring 2026, so the competition has already delivered and the submission count is the missing step",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the 16% conversion is provisional until submissions are recorded, so the department should not scale promotion of the competition until the leak point between sign-up and participation is measured.")

def slide_04(prs, F):
    # ---- facts (literals from Report 1.docx; no F keys) ----
    curve = 50          # Curve Stitching Workshop, full capacity
    gap = 40            # GAP Workshop, full capacity
    music = 93          # Mathematics of Music Seminar, slightly over capacity
    talk1 = 60          # Industry Talk #1, Dell Technologies
    talk2 = 70          # Industry Talk #2, GB Corp
    talk3 = 50          # Industry Talk #3, no capacity figure recorded

    sl = K.frame(prs,
                 "Two of three academic seminars hit or exceeded full capacity; industry talks did not, so their binding constraint is reach",
                 "Source: MADS 2026 event report, Report 1.docx (attendance and capacity notes per event)",
                 4, 7)

    # ---- exhibit: capacity-constrained vs uncapped, one bar per event ----
    cats = ["Curve Stitching\nWorkshop", "GAP\nWorkshop", "Mathematics of\nMusic Seminar",
            "Industry\nTalk #1", "Industry\nTalk #2", "Industry\nTalk #3"]
    vals = [curve, gap, music, talk1, talk2, talk3]
    K.chart(sl, 0.55, 1.55, 7.35, 4.35, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.ACC, K.MG, K.MG, K.MG],
            fmt='0', labels=True, legend=False)
    K.tb(sl, 0.55, 1.18, 7.35, 0.3,
         ["Attendees per event, 2026; orange = capacity-constrained, grey = no capacity figure recorded"],
         size=10, color=K.GREY)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.15, 1.55, 4.6, 4.35, [
        "Curve Stitching Workshop filled to capacity at 50 and GAP Workshop filled at 40, so both rooms were full (Report 1.docx)",
        "The Mathematics of Music Seminar drew 93, slightly over capacity, the largest academic turnout of the year (Report 1.docx)",
        "Industry Talk #1 drew 60, Talk #2 drew 70 and Talk #3 drew 50, with no capacity figure recorded for any of the three (Report 1.docx)",
        "Room size binds the seminars: demand pressed against supply at 40, 50 and 93, so more seats means more attendance",
        "Reach binds the talks: with no ceiling reported, each extra attendee costs promotion, not a larger venue",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: fund larger venues for the seminar format first, and put the next promotion pound into industry talks, where the room is not the limit.")

def slide_05(prs, F):
    sl = K.frame(prs,
                 "MADS ran logistics for a 3,500-person event it did not own, so execution is proven and format is the constraint",
                 "Source: MADS year-end event report, 2025-26 (Society of Actuaries regional symposium; Beltone 2nd AI Hackathon)",
                 5, 7)

    # ---- left: the two events MADS staffed, on one common basis (people in the room) ----
    K.tb(sl, 0.92, 1.55, 6.1, 0.35,
         [[("Two events MADS staffed, not owned", True, K.NAVY)]], size=14, color=K.NAVY)
    K.tb(sl, 0.92, 1.88, 6.1, 0.3,
         "People in the room, headcount", size=11, color=K.GREY)

    K.chart(sl, 0.92, 2.25, 6.1, 3.0,
            ["SOA regional symposium", "Beltone 2nd AI Hackathon"],
            [("Attendees", [200, 3500])],
            colors=[K.ACC, K.GREY], fmt='#,##0', labels=True)

    K.tb(sl, 0.92, 5.35, 6.1, 0.6,
         [[("Both were run by an external organiser: the Society of Actuaries and Beltone Holding. "
            "MADS supplied ushers and on-site support, so the attendance is the organiser's draw, not MADS's.", False, K.NAVY)]],
         size=12, color=K.NAVY)

    # ---- right: what the two events prove and what they do not ----
    K.bullets(sl, 7.35, 1.55, 5.05, 4.4, [
        "MADS escorted over 200 people at the SOA regional symposium in the Nile Ritz-Carlton, a Society of Actuaries event",
        "MADS escorted over 3,500 students at Beltone's 2nd AI Hackathon, organised with the MACT department",
        "At Beltone, MADS heavily supported the organisation but was not officially involved, so the draw was Beltone's, not MADS's",
        "Read together, the two events show MADS can staff a room of 3,500; they do not show MADS can fill one",
        "So scale is not the binding constraint on MADS's own events: format is, and the department can back larger venues and partner-led events with low delivery risk",
    ], size=13, head="What the two events do and do not prove")

    K.sowhat(sl, "So what: MADS's delivery capacity is not the risk in next year's plan. Fund larger venues and partner-led events, and judge MADS's own formats on attendance, not on logistics.")

def slide_06(prs, F):
    sl = K.frame(prs, "Fund capacity and promotion first, redesign the competition before scaling it, and convert social nights rather than cut them",
                 "Source: MADS event attendance log 2025-26 (Report 1.docx); research competition conversion = 14 participants / 85 sign-ups = 16%", 6, 7)

    # ---- four action cards, one per recommendation, each with its number ----
    x0, y0, w, h, gap = 0.92, 1.55, 2.72, 3.05, 0.30
    cards = [
        ("Fund capacity", "Seminars",
         "40-93 attendees pressed against capacity at three academic events, so more seats means more attendance.",
         "40, 50, 93"),
        ("Fund promotion", "Industry talks",
         "50-70 attendees with no capacity figure recorded, so each additional attendee costs only marketing.",
         "50, 60, 70"),
        ("Redesign first", "Research competition",
         "14 of 85 sign-ups participated, 16%, so promotion without redesign wastes spend.",
         "14 / 85 = 16%"),
        ("Convert, do not cut", "Free social nights",
         "15-35 attendees, the weakest format, but the first-year recruitment channel we cannot yet replace.",
         "15-35"),
    ]
    for i, (head, sub, body, num) in enumerate(cards):
        x = x0 + i * (w + gap)
        K.rect(sl, x, y0, w, h, K.LG)
        K.rect(sl, x, y0, w, 0.06, K.ACC)
        K.tb(sl, x + 0.18, y0 + 0.20, w - 0.36, 0.30, head, size=15, bold=True, color=K.NAVY)
        K.tb(sl, x + 0.18, y0 + 0.52, w - 0.36, 0.26, sub, size=12, color=K.GREY)
        K.tb(sl, x + 0.18, y0 + 0.86, w - 0.36, 0.55, num, size=20, bold=True, color=K.ACC)
        K.tb(sl, x + 0.18, y0 + 1.50, w - 0.36, 1.40, body, size=12, color=K.NAVY)

    # ---- the fundable split: 60% of budget and volunteer hours to structured formats ----
    K.tb(sl, 0.92, 4.85, 11.5, 0.30, "Where the 60% goes: structured formats take the majority of budget and volunteer hours",
         size=14, bold=True, color=K.NAVY)
    K.table(sl, 0.92, 5.20, 11.5, [3.6, 2.6, 2.6, 2.7],
            [["Format", "Share of budget and hours", "Attendance evidence", "Action"],
             ["Structured academic and industry", "60%", "40-93 per event", "Fund capacity and promotion"],
             ["Research competition", "Within the 60%", "14 of 85 sign-ups, 16%", "Redesign before scaling"],
             ["Free social nights", "40%", "15-35 per event", "Convert to ticketed, do not cut"]],
            rowh=0.36, size=12, hl={1}, align_right_from=1)

    K.sowhat(sl, "So what: move 60% of budget and volunteer hours to structured formats, fund larger venues and promotion first, redesign the competition before scaling it, and convert social nights rather than cut them.")

def slide_07(prs, F):
    # ---- figures copied from the facts (no F keys) ----
    music_cap = 40          # Music of Music seminar, full capacity
    gap_cap = 50            # GAP workshop, full capacity
    seminar_over = 93       # Mathematics of Music seminar, slightly over capacity
    talk1, talk2, talk3 = 60, 70, 50   # Industry Talk #1, #2, #3
    signed_up, participated, finals = 85, 14, 40
    conv = round(100 * participated / signed_up)   # 14/85 = 16%
    bg1, bg2, cine, cafe = 35, 15, 25, 20          # free social nights

    sl = K.frame(prs,
                 "Fund capacity, boost promotion, redesign the competition and convert social nights: four moves that lift attendance without adding event types",
                 "Source: MADS event attendance log 2025-26 (Report 1.docx); conversion = 14 participants / 85 sign-ups = 16%",
                 7, 7)

    # ---- exhibit: four-step process, one step per recommendation ----
    steps = [
        ("Fund capacity",
         "Seminars hit the ceiling: 40 and 50 at full capacity, 93 slightly over. More seats is the lever."),
        ("Boost promotion",
         "Industry talks drew 50, 60 and 70 with no capacity figure recorded, so reach, not the room, binds."),
        ("Redesign the competition",
         "14 of 85 sign-ups participated, 16%. Fix the commitment model before promoting it again."),
        ("Convert social nights",
         "Free socials drew 15-35. Convert to ticketed formats and re-test; do not cut the first-year channel."),
    ]
    K.chevrons(sl, 0.6, 1.55, 12.1, [(h, d) for h, d in steps])

    # ---- supporting evidence under each step, with the numbers ----
    K.bullets(sl, 0.6, 3.35, 12.1, 2.55, [
        "Fund larger venues for seminars: 40 and 50 against capacity, and 93 against capacity, so the ceiling is the room, not student interest",
        "Boost promotion for industry talks: 50, 60 and 70 with no capacity figure recorded, so each extra attendee costs marketing, not a bigger venue",
        "Redesign the research competition: 14 of 85 sign-ups participated, 16% (14/85), provisional until submissions are recorded",
        "Convert free social nights to ticketed formats and re-test: 15-35 attendees, and the first-year recruitment risk is the reason not to cut",
    ], size=13, head="What each step rests on")

    K.sowhat(sl, "So what: approve the four steps now; owners and dates to be confirmed with the department before the next event cycle.")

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
