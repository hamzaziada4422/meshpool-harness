import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # Page 1 of 7 - executive summary. All numbers are literals from the facts.
    BUDGET = 200000          # 2027 events budget, EGP (planning assumption stated on page)
    SHIFT = 120000           # 60% of budget
    TARGET = 500             # target attendees
    CPA = 240                # EGP per attendee = 120,000 / 500
    sl = K.frame(prs,
        "Shift 60% of the 2027 budget (EGP 120,000) into industry talks and capped seminars, targeting 500 attendees at EGP 240 each",
        "Source: MADS event record 2025-26 (Report 1.docx); 2027 budget and target are MADS planning assumptions; KPI benchmarks from eventsair.com, 19 Aug 2025",
        1, 7)

    # ---- Left column: the sized recommendation, three reasons, the condition ----
    x, y, w = 0.6, 1.55, 6.1
    K.tb(sl, x, y, w, 0.35, ["The recommendation"], size=14, bold=True, color=K.ACC)
    K.tb(sl, x, y + 0.38, w, 0.95,
         [[("Reallocate ", False, K.NAVY), ("EGP 120,000", True, K.ACC),
           (" (60% of the EGP 200,000 2027 events budget) from socials and the research competition to industry talks and capacity-capped seminars, targeting ", False, K.NAVY),
           ("500 attendees at EGP 240 each", True, K.ACC), (".", False, K.NAVY)]],
         size=14, color=K.NAVY)

    K.tb(sl, x, y + 1.45, w, 0.3, ["Three reasons"], size=14, bold=True, color=K.ACC)
    K.bullets(sl, x, y + 1.80, w, 2.55, [
        "Capped and industry-linked formats fill or exceed the room: 93 at the music-mathematics seminar, 50 and 40 at full capacity, and 50 to 70 across three of four industry talks",
        "Socials and the research competition run small: Board Game Night #2 drew about 35, the music session 20, and the research competition 14 participants against 85 sign-ups",
        "Partner events add reach at no MADS cost: over 3,500 students ushered at Beltone's AI Hackathon and over 200 at another partner event",
    ], size=13)

    K.tb(sl, x, y + 4.45, w, 0.75,
         [[("Condition: ", True, K.ACC),
           ("no MADS cost, attendance-rate or satisfaction data exists, so 2027 funding is released only on reporting cost per attendee and a post-event satisfaction score within 30 days of each event.", False, K.NAVY)]],
         size=13, color=K.NAVY)

    # ---- Right column: the arithmetic of the ask ----
    rx, rw = 7.0, 5.73
    K.tb(sl, rx, y, rw, 0.35, ["How the EGP 120,000 is sized"], size=14, bold=True, color=K.ACC)
    K.table(sl, rx, y + 0.40, rw, [3.4, 2.33], [
        ["Input", "Value"],
        ["2027 events budget (assumption)", "EGP 200,000"],
        ["Share shifted to talks and capped seminars", "60%"],
        ["Amount reallocated", "EGP 120,000"],
        ["Target attendees", "500"],
        ["Cost per attendee (120,000 / 500)", "EGP 240"],
    ], rowh=0.42, size=13, hl={3, 5}, align_right_from=1)

    K.tb(sl, rx, y + 3.05, rw, 0.3, ["What the record shows today"], size=14, bold=True, color=K.ACC)
    K.bullets(sl, rx, y + 3.40, rw, 1.85, [
        "Best own-event draw: 93, slightly over capacity (music-mathematics seminar)",
        "Full-capacity draws: 50 (curve stitching) and 40 (GAP workshop)",
        "Industry talks: 60, 70, 50 and 25 across four sessions",
        "Partner reach: over 3,500 students at Beltone's AI Hackathon, over 200 at another partner event",
    ], size=13)

    K.sowhat(sl, "So what: approve the EGP 120,000 shift now on the attendance evidence, and make the second half of the 2027 budget conditional on cost per attendee and satisfaction reporting.")

def slide_02(prs, F):
    sl = K.frame(prs, "Capped seminars and industry talks fill the room; socials and the research competition run at a fraction of it",
                 "Source: MADS 2026 event record, Report 1.docx (attendance by event)", 2, 7)

    # ---- figures (literals from the facts) ----
    music = 93          # music-mathematics seminar, slightly over capacity
    curve = 50          # Curve Stitching Workshop, full capacity
    gap = 40            # GAP Workshop, full capacity
    talk1 = 60          # Industry Talk #1
    talk2 = 70          # Industry Talk #2
    talk3 = 50          # third industry talk
    talk4 = 25          # fourth industry talk
    bgn2 = 35           # Board Game Night #2
    bgn1 = 15           # Board Game Night #1
    cine = 25           # CineMADS
    cafe = 20           # MADS Study Cafe
    rc_part = 14        # research competition participants
    rc_sign = 85        # research competition sign-ups
    conv = rc_part / rc_sign * 100.0   # 16.5%

    # ---- exhibit: own-event attendance, capped/industry in accent, social/research muted ----
    cats = ["Music-maths\nseminar", "Industry\nTalk #2", "Industry\nTalk #1",
            "Curve Stitching\nworkshop", "GAP\nworkshop", "Industry\nTalk #3",
            "Board Game\nNight #2", "CineMADS", "Study\nCafe", "Board Game\nNight #1",
            "Research comp\nparticipants"]
    vals = [music, talk2, talk1, curve, gap, talk3, bgn2, cine, cafe, bgn1, rc_part]
    cols = [K.ACC, K.ACC, K.ACC, K.ACC, K.ACC, K.ACC, K.GREY, K.GREY, K.GREY, K.GREY, K.GREY]
    K.chart(sl, 0.4, 1.45, 7.5, 4.5, cats, [("Attendees", vals)], colors=cols,
            fmt='0', labels=True, legend=False)

    K.bullets(sl, 8.1, 1.45, 4.8, 4.5, [
        "Capped seminars fill or exceed the room: 93 at the music-mathematics seminar, 50 and 40 at full capacity",
        "Industry talks ran 70, 60, 50 and 25 across four sessions, a range of 25 to 70",
        "Socials run small: Board Game Night #2 drew ~35, CineMADS 25, the Study Cafe 20 and Board Game Night #1 15",
        "The research competition drew 14 participants from 85 sign-ups, a 16% conversion",
        "Partner ushering reached over 3,500 students at Beltone's AI Hackathon and over 200 at another partner event, at no MADS cost",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the constraint, not the content, sets the ceiling, so shift marginal budget to capped and industry-linked formats.")

def slide_03(prs, F):
    # ---- figures (literals from the facts; no F reads) ----
    beltone = 3500          # F268: over 3,500 students at Beltone's 2nd AI Hackathon
    soa = 200               # F265: over 200 people at the SOA regional symposium
    own_best = 93           # F258: music-mathematics seminar, slightly over capacity
    own_second = 70         # F263: Industry Talk #2
    own_third = 60          # F261: Industry Talk #1
    ratio = beltone / own_best          # 37.6x
    ratio_r = round(ratio)              # 38x
    soa_ratio = soa / own_best          # 2.2x

    sl = K.frame(prs,
                 "Partner events reach 3,500 students at no MADS cost, 38x MADS's best own-event draw of 93",
                 "Source: MADS year-end event record, Report 1.docx (Beltone AI Hackathon, SOA Regional Symposium, Mathematics of Music Seminar); today 09 December 2026",
                 3, 7)

    # ---- exhibit: horizontal bars, partner reach vs MADS own events ----
    cats = ["Beltone AI Hackathon (partner)", "SOA Regional Symposium (partner)",
            "Mathematics of Music (own best)", "Industry Talk #2 (own)", "Industry Talk #1 (own)"]
    vals = [beltone, soa, own_best, own_second, own_third]
    K.chart(sl, 0.6, 1.55, 7.3, 4.35, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.GREY, K.GREY, K.GREY],
            fmt='0', horizontal=True, labels=True)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.15, 1.55, 4.55, 4.35, [
        "MADS ushered over 3,500 students at Beltone's 2nd AI Hackathon, an event MADS did not run (Report 1.docx)",
        "MADS also ushered over 200 people at the SOA Regional Symposium, again at no MADS cost (Report 1.docx)",
        "MADS's best own-event draw was 93 at the Mathematics of Music seminar, slightly over capacity (Report 1.docx)",
        "3,500 / 93 = 37.6x, rounded to 38x: the partner channel reaches roughly 38 times MADS's best own event",
        "The cost and effort sit with the partner, so 38x is a cost-efficiency claim, not a like-for-like attendance comparison",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: formalise partner ushering as a deliberate low-cost reach channel rather than counting it as incidental support.")

def slide_04(prs, F):
    # ---- page 4: research competition funnel -------------------------------------------
    sl = K.frame(prs,
                 "The research competition converted 85 sign-ups into 14 participants, a 16% conversion",
                 "Source: MADS Report 1.docx, MADS Research Competition entry (sign-ups 85, participants 14, final-presentation attendees 40, presentations due Spring 2026)",
                 4, 7)

    # ---- figures (literals from the facts; arithmetic done here) ------------------------
    signups = 85          # F254
    participants = 14     # F251
    final_att = 40        # F252
    conv = participants / signups * 100.0   # 16.47% -> shown as 16%
    finals_mult = final_att / participants  # 2.86x

    # ---- exhibit: funnel, left two thirds ----------------------------------------------
    K.library(sl, "pyramid_funnel", [
        ("85 signed up", "Every student who registered for the research competition"),
        ("14 participated", "16% of sign-ups: 14 / 85 = 16%"),
        ("40 at the finals", "Final-presentation audience, 2.9x the participant pool"),
    ], box=(0.6, 1.55, 7.3, 4.35))

    # ---- supporting evidence, right column ---------------------------------------------
    K.bullets(sl, 8.15, 1.55, 4.55, 4.35, [
        "85 students signed up, the largest sign-up pool of any MADS event this year",
        "Only 14 participated, a 16% sign-up-to-participation conversion (14 / 85)",
        "40 attended the final presentations, 2.9x the participant pool",
        "Presentations were due in Spring 2026 and the record gives no final submission count, so 16% is the only conversion the facts support",
        "The gap sits between intent and delivery, not between interest and the room: the finals drew 40",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: the format loses students between sign-up and delivery, so restructure it with enforced milestones or fold it into the industry-talk series.")

def slide_05(prs, F):
    sl = K.frame(prs, "Concentrating on proven formats beats spreading evenly or keeping all formats with caps and a fee",
                 "Source: MADS 2026 event record (Report 1.docx); benchmark KPIs from event-management norms, no MADS cost data exists", 5, 7)

    # ---- headline numbers, all from the facts ----
    budget = 200000          # EGP 2027 events budget (F1)
    shift = budget * 0.6     # EGP 120,000 shifted
    fee = 240                # EGP per attendee target
    target = 500             # attendees targeted
    own_best = 93            # music-mathematics seminar (F258)
    partner = 3500           # Beltone AI Hackathon audience (F268)
    partner2 = 200           # second partner event (F265)
    signups = 85             # research competition sign-ups (F254)
    participants = 14        # research competition participants (F251)
    conv = participants / signups * 100.0   # 16.5%

    # ---- option table: same rows, same criteria for every option ----
    rows = [
        ["Option", "Proven demand", "Reach", "Cost efficiency", "Measurability"],
        ["A  Concentrate on capped and industry-linked formats (recommended)",
         "Yes: 93, 50, 40 at or over capacity; talks 60, 70, 50, 25",
         "Own events plus partner ushering: 3,500 and 200",
         "Unknown: no MADS cost data",
         "Attendance only; no cost or satisfaction data"],
        ["B  Spread budget evenly across all formats",
         "No: socials 35, 15, 20; research 14 of 85",
         "Own events only, best 93",
         "Unknown: no MADS cost data",
         "Attendance only; no cost or satisfaction data"],
        ["C  Keep all formats, add caps and a paid fee to socials and research",
         "Unproven: caps and fees untested in 2026",
         "Own events only, best 93",
         "Unknown: no MADS cost data",
         "Attendance only; no cost or satisfaction data"],
    ]
    K.table(sl, 0.6, 1.55, 12.13, [2.55, 2.55, 2.35, 2.34, 2.34], rows,
            rowh=0.62, size=11, hl={1},
            fmt={(1, 0): dict(bold=True, color=K.ACC), (0, 0): dict(bold=True)})

    # ---- the deciding comparison, drawn as a bar exhibit ----
    K.chart(sl, 0.6, 4.35, 6.0, 1.55,
            ["Own best (music seminar)", "Partner event 1", "Partner event 2"],
            [("Attendees", [own_best, partner, partner2])],
            colors=[K.ACC, K.GREY, K.GREY], fmt='0',
            labels=True, legend=False)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 6.9, 4.35, 5.83, 1.55, [
        "Option A is the only option whose demand is already proven: 93 at the music-mathematics seminar, 50 and 40 at full capacity, and 60, 70, 50 and 25 across four industry talks",
        "Option B spreads the same EGP 200,000 across formats that drew 35, 15 and 20, and a research competition that converted 85 sign-ups into 14 participants (16%)",
        "Option C adds caps and a fee to formats with no 2026 evidence that either lifts attendance, so it is a test, not a proven fix",
        "Cost efficiency and measurability are unknown for all three options: MADS holds no cost-per-attendee, attendance-rate or satisfaction data",
    ], size=11, head="Why A wins on the evidence available")

    K.sowhat(sl, "So what: approve Option A, shift EGP 120,000 (60% of the EGP 200,000 budget) into industry talks and capped seminars targeting 500 attendees at EGP 240 each, and make the shift conditional on 2027 cost-per-attendee and satisfaction reporting.")

def slide_06(prs, F):
    # Page 6 of 7: the measurement gap and the conditions attached to 2027 funding.
    # Every number below is copied from the facts; nothing is invented.
    sl = K.frame(prs,
                 "MADS cannot yet prove value for money, so 2027 funding is conditional on cost per attendee and satisfaction",
                 "Source: MADS event record 2025-26 (Report 1.docx); EventsAir, 10 event KPIs, 19 Aug 2025 (cost per attendee, attendance rate, registration conversion, retention)",
                 6, 7)

    # ---- Exhibit: challenge matrix, four missing measures against their benchmarks ----
    rows = [
        ["Measure MADS does not report", "Benchmark in the record", "Status"],
        ["Cost per attendee", "$250 per attendee for a $50,000 event drawing 200", "Not recorded"],
        ["Attendance rate", "60-80% is the in-person norm", "Not recorded"],
        ["Registration conversion", "5% is the worked benchmark", "Not recorded"],
        ["Satisfaction and retention", "Retention rate is a standard event KPI", "Not recorded"],
    ]
    K.table(sl, 0.6, 1.55, 12.13, [4.6, 5.0, 2.53], rows, rowh=0.52, size=13,
            fmt={(0, 0): dict(fill=K.NAVY, bold=True, color=K.WHITE),
                 (0, 1): dict(fill=K.NAVY, bold=True, color=K.WHITE),
                 (0, 2): dict(fill=K.NAVY, bold=True, color=K.WHITE),
                 (1, 2): dict(fill=K.LG, bold=True, color=K.NAVY),
                 (2, 2): dict(fill=K.LG, bold=True, color=K.NAVY),
                 (3, 2): dict(fill=K.LG, bold=True, color=K.NAVY),
                 (4, 2): dict(fill=K.LG, bold=True, color=K.NAVY)})

    # ---- The condition: the two KPIs funding is tied to ----
    K.tb(sl, 0.6, 4.35, 12.13, 0.35,
         ["Condition attached to the 2027 allocation"],
         size=14, bold=True, color=K.NAVY)

    K.kpi_cards(sl, 0.6, 4.75, 12.13, [
        ("EGP 240", "Cost per attendee, ceiling",
         "The 2027 plan prices 500 attendees at EGP 240 each; no 2025-26 event was costed"),
        ("4 / 5", "Post-event satisfaction, floor",
         "No satisfaction or retention score was collected for any 2025-26 event"),
        ("Mid-year 2027", "Review point",
         "Funding continues only if both measures are reported at the mid-year review"),
    ], h=1.15)

    K.sowhat(sl, "So what: approve the reallocation on the attendance evidence, but release the second half of 2027 funding only when cost per attendee and satisfaction are reported at the mid-year review.")

def slide_07(prs, F):
    sl = K.frame(prs, "Fund industry talks and capped seminars, formalise partner ushering, and restructure the research competition",
                 "Source: MADS 2025-26 event record (Report 1.docx); EventsAir event KPI benchmarks, 19 Aug 2025", 7, 7)

    # ---- the ask, sized, on the face of the page ----
    K.rect(sl, 0.6, 1.45, 12.13, 0.95, K.LG)
    K.tb(sl, 0.8, 1.52, 11.7, 0.8,
         [[("The ask: ", True, K.NAVY),
           ("move EGP 120,000 (60% of the 2027 events budget) into industry talks and capacity-capped seminars, "
            "targeting 500 attendees at EGP 240 each, and make the release conditional on two new KPIs.", False, K.NAVY)]],
         size=14, anchor='m')

    # ---- five actions, each with its number ----
    rows = [
        ("1", "Shift the marginal calendar, room and staff time",
         "Capped and industry-linked formats already fill or exceed the room: 93 at the music-mathematics seminar, "
         "50 and 40 at full capacity, and 50 to 70 across three of four industry talks. Socials and the research "
         "competition do not: ~35, 20 and 14 participants."),
        ("2", "Negotiate a standing series with employers",
         "Industry talks drew 60, 70, 50 and 25 across four sessions, the only format that repeats at scale. "
         "Replace ad hoc invitations with a committed calendar of employer sessions."),
        ("3", "Formalise partner ushering as a reach channel",
         "MADS ushered over 3,500 students at Beltone's 2nd AI Hackathon and over 200 at another partner event, "
         "at no MADS cost. Count it as a deliberate channel, not incidental support."),
        ("4", "Restructure the research competition",
         "85 signed up, 14 participated, a 16% conversion, with presentations due in Spring 2026 and no interim "
         "deadlines. Shorten it to milestone-based rounds, or fold it into the industry-talk series as one showcase."),
        ("5", "Attach the funding condition",
         "No MADS cost, attendance-rate or satisfaction data exists. Release 2027 funding only against cost per "
         "attendee and a post-event satisfaction score reported within 30 days of each event."),
    ]
    y = 2.55
    for num, head, detail in rows:
        K.badge(sl, 0.6, y + 0.02, 0.34, num)
        K.tb(sl, 1.05, y, 11.68, 0.28, [[(head, True, K.NAVY)]], size=14)
        K.tb(sl, 1.05, y + 0.28, 11.68, 0.42, [[(detail, False, K.GREY)]], size=12)
        y += 0.72

    K.sowhat(sl, "So what: approve the EGP 120,000 reallocation now on the attendance evidence, and make the second "
                 "tranche conditional on cost per attendee and satisfaction being reported from 2027.")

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
