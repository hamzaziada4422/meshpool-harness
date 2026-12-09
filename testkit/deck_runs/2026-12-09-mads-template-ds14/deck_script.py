import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    """Executive summary: the answer, sized, with the five supporting facts."""
    sl = K.frame(prs,
                 "Scale the formats that fill rooms and reach 3,500 through partnership, redesign the research competition, cut the socials",
                 "Source: MADS 2025-26 event report (Report 1.docx), event attendance records; drop-off = (85 - 14) / 85 = 84%",
                 1, 7)

    # ---- the answer, stated once, in one sentence -------------------------
    K.tb(sl, 0.6, 1.40, 12.1, 0.60,
         [[("Recommendation: ", True, K.NAVY),
           ("fund four flagship formats in 2027 (interdisciplinary seminars, industry talks, partnership ushering, a redesigned research competition) and cut the recurring socials, which fell from ~35 to 15 attendees.",
            False, K.NAVY)]],
         size=15, anchor='t')

    # ---- the five supporting facts, each with its number ------------------
    rows = [
        ("Scale", "Interdisciplinary seminars",
         "93 attendees, slightly over capacity",
         "The math-music seminar filled Gerhart Theatre; demand, not promotion, is the constraint."),
        ("Scale", "Industry talks",
         "60 and 70 attendees, above the room MADS books",
         "Both talks beat the 50-person full-capacity ceiling of the seminar room."),
        ("Scale", "Partnership ushering",
         "3,500 students reached at near-zero programming cost",
         "Beltone AI Hackathon 2nd edition; MADS supported organisation, not the programme."),
        ("Redesign", "Research competition",
         "85 signed up, 14 participated, 84% drop-off",
         "Presentations sit in Spring 2026, a multi-month gap with no intermediate milestone."),
        ("Cut", "Recurring socials",
         "Board Game Night fell from ~35 to 15; other socials drew 20 and 25",
         "Repetition, not promotion, is what decays: the second edition lost 20 attendees."),
    ]

    y = 2.14
    for tag, name, number, why in rows:
        chip_fill = K.ACC if tag in ("Scale", "Redesign") else K.GREY
        K.rect(sl, 0.6, y, 0.95, 0.62, chip_fill)
        K.tb(sl, 0.6, y, 0.95, 0.62, tag, size=12, bold=True,
             color=K.WHITE, align='c', anchor='m')
        K.tb(sl, 1.68, y, 2.55, 0.62, name, size=13, bold=True,
             color=K.NAVY, anchor='m')
        K.tb(sl, 4.30, y, 3.55, 0.62, number, size=13, bold=True,
             color=K.ACC, anchor='m')
        K.tb(sl, 7.95, y, 4.75, 0.62, why, size=12, color=K.NAVY, anchor='m')
        y += 0.72

    # ---- the so-what ------------------------------------------------------
    K.sowhat(sl,
             "So what: stop funding MADS as a portfolio of equal events. Four formats fill or exceed their rooms; the recurring socials lose half their audience on the second run. Concentrate the 2027 budget on the four flagship formats and fix the research competition's sign-up-to-participation leak before scaling it.",
             y=6.12)

def slide_02(prs, F):
    """Page 2: owned-event attendance spread vs partnership ushering reach."""
    sl = K.frame(prs,
                 "Owned events run from 15 to 93, while partnership ushering reaches 3,500 at near-zero cost",
                 "Source: MADS 2026 event report (Report 1.docx), event attendance log; Beltone AI Hackathon 2nd Edition ushering record",
                 2, 7)

    # ---- figures: literals from the facts, arithmetic done here ----
    seminar     = 93      # math-music seminar, slightly over capacity
    talk2       = 70      # Industry Talk #2
    talk1       = 60      # Industry Talk #1
    research_su = 85      # research competition sign-ups
    cap_a       = 50      # Curve Stitching Workshop, full capacity
    cap_b       = 40      # GAP Workshop, full capacity
    cine        = 25      # CineMADS
    cafe        = 20      # MADS Study Cafe
    bg2         = 15      # Board Game Night #2
    usher       = 3500    # Beltone AI Hackathon ushering reach
    spread      = seminar - bg2        # 78
    gap_partner = usher - seminar      # 3,407

    # ---- exhibit: owned events, one bar each, top bar accented ----
    cats = ["Math-music\nseminar", "Industry\nTalk #2", "Industry\nTalk #1",
            "Research comp.\nsign-ups", "Curve stitching\n(full cap.)", "GAP workshop\n(full cap.)",
            "CineMADS", "Study cafe", "Board Game\nNight #2"]
    vals = [seminar, talk2, talk1, research_su, cap_a, cap_b, cine, cafe, bg2]
    K.chart(sl, 0.55, 1.62, 7.55, 4.28, cats, [("Attendees", vals)],
            colors=[K.ACC] + [K.NAVY] * 8, fmt='0', legend=False, labels=True)
    K.tb(sl, 0.55, 1.22, 7.55, 0.32,
         "MADS-owned events, attendees per event (research competition shown as sign-ups)",
         size=11, color=K.GREY)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.42, 1.62, 4.38, 4.28, [
        "Top owned event: the math-music seminar drew 93, slightly over capacity",
        "Industry talks drew 70 and 60, both above the 50-seat room MADS books",
        "Two workshops hit full capacity at 50 and 40, so the room, not demand, is the cap",
        "Research competition signed up 85, the largest owned-event commitment of the year",
        "Bottom owned events: Board Game Night #2 drew 15, Study Cafe 20, CineMADS 25",
        "Owned-event spread: 93 minus 15 = 78 attendees between best and worst",
        "Partnership ushering at Beltone's AI Hackathon reached 3,500, 3,407 more than the top owned event, at near-zero programming cost",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: fund the 93, 70/60 and 85-sign-up formats and book larger rooms; the 15-25 socials and the 3,500 ushering reach are separate budgets, not one attendance curve.")

def slide_03(prs, F):
    sl = K.frame(prs, "The research competition fills the room with 85 sign-ups but loses 84% before participation",
                 "Source: MADS 2026 event report, research competition (85 signed up, 14 participated, 40 attended the final presentations, presentations Spring 2026). Drop-off = (85 - 14) / 85 = 84%; participation rate = 14 / 85 = 16%; finals-to-participant multiple = 40 / 14 = 2.9x. No-show benchmarks: pheedloop.com Event Data Lab Report #06, 26 May 2026; knvilabs.com no-show benchmarks, 24 Oct 2026.",
                 3, 7)

    # ---- figures: literals from the facts, arithmetic done here ----
    signups = 85
    participants = 14
    final_att = 40
    lost = signups - participants                      # 71
    drop = round(lost / signups * 100)                 # 84%
    conv = round(participants / signups * 100)         # 16%
    finals_mult = round(final_att / participants, 1)   # 2.9x

    # ---- exhibit: funnel, left ----
    K.library(sl, 'pyramid_funnel', [
        ("85 signed up", "100% of the sign-up list"),
        ("14 participated", "16% of sign-ups; 71 never competed"),
        ("40 attended the final presentations", "2.9x the 14 participants"),
    ], box=(0.92, 1.95, 6.1, 3.9))

    # ---- evidence beside it ----
    K.bullets(sl, 7.35, 1.95, 5.05, 3.9, [
        "85 signed up and 14 participated: 71 students, or 84% of the sign-up list, were lost before anyone competed",
        "Participation rate is 14 / 85 = 16%, so about one in six sign-ups reached the competition itself",
        "The 40 who attended the final presentations is 2.9x the 14 participants, so the finals draw an audience the competition does not convert",
        "Presentations are in Spring 2026, a multi-month gap from sign-up with no intermediate milestone in the report",
        "Free events typically no-show 34-60% (median 34%); MADS's 84% is a sign-up-to-participation loss, a later stage than a no-show, so it is not directly comparable",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: do not scale the research competition as it stands; add staged milestones and check-ins before sign-up, or the 84% leak scales with it.")

def slide_04(prs, F):
    # ---- figures (literals from the facts; no F lookups) ----
    beltone_reach = 3500          # F268: MADS team ushered, over 3500 students attended
    soa_reach = 200               # F265: SOA regional symposium, over 200 people attended
    owned_top = 200               # F245: largest MADS-owned event drew 200+
    extra_reach = beltone_reach - owned_top   # 3,300 additional students reached

    sl = K.frame(prs,
                 "Partnership ushering reached 3,500 students at near-zero programming cost, reframing what MADS counts as success",
                 "Source: MADS 2026 event report, Beltone AI Hackathon 2nd Edition and Society of Actuaries regional symposium entries",
                 4, 7)

    # ---- exhibit: one chart, same unit (students reached), accent on the partnership bar ----
    K.tb(sl, 0.92, 1.55, 11.5, 0.3,
         ["Students reached per event, MADS-owned events against partnership ushering"],
         size=12, color=K.GREY, bold=False)

    K.chart(sl, 0.92, 1.95, 7.4, 3.9,
            ["Largest owned event", "SOA symposium (ushered)", "Beltone AI Hackathon (ushered)"],
            [("Students reached", [owned_top, soa_reach, beltone_reach])],
            colors=[K.GREY, K.GREY, K.ACC], fmt='0', labels=True, legend=False)

    K.tb(sl, 0.92, 5.90, 7.4, 0.4,
         ["Beltone AI Hackathon 2nd Edition: MADS heavily supported organization and ushered; over 3,500 students attended (report, 2026)."],
         size=10, color=K.GREY)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.55, 1.95, 3.9, 3.9, [
        "Beltone ushering reached 3,500 students, 3,300 more than the largest MADS-owned event at 200+ (report, 2026)",
        "MADS heavily supported organization at near-zero programming cost, so the reach came without owned-event spend (report, 2026)",
        "SOA regional symposium ushering reached over 200, the same order as the largest owned event (report, 2026)",
    ], size=12, head="What the numbers say")

    K.sowhat(sl, "So what: count partnership ushering as a distinct reach channel in 2027, separate from the owned-events budget, and set a target of 2-3 ushering slots a year.")

def slide_05(prs, F):
    sl = K.frame(prs, "Three of four formats justify defence in 2027; the research competition needs staged milestones before it scales",
                 "Source: MADS 2025-26 event report (Report 1.docx): math-music seminar 93, Industry Talks 60 and 70, research competition 85 sign-ups and 14 participants, Beltone AI Hackathon ushering 3,500, Curve Stitching and GAP workshops 50 and 40 at full capacity", 5, 7)

    # ---- the four formats, scored on one test: does the format fill the room it books? ----
    rows = [
        ["Format", "Best attendance", "Room test", "Relative cost", "2027 verdict"],
        ["Interdisciplinary seminars", "93 (over capacity)", "Fills and oversubscribes", "Low-medium", "Defend and scale"],
        ["Industry talks", "70 and 60", "Above the 50-seat room", "Low", "Defend and scale"],
        ["Partnership ushering", "3,500 reached", "Partner venue, not MADS room", "Near zero", "Defend and scale"],
        ["Research competition", "85 sign-ups, 14 participated", "Fills on paper, 84% drop-off", "High", "Redesign before scaling"],
    ]
    K.table(sl, 0.4, 1.45, 7.4, [1.85, 1.55, 1.75, 1.05, 1.20], rows, rowh=0.62, size=11,
            hl={4}, align_right_from=1,
            fmt={(4, 4): dict(bold=True, color=K.ACC),
                 (1, 4): dict(bold=True, color=K.NAVY),
                 (2, 4): dict(bold=True, color=K.NAVY),
                 (3, 4): dict(bold=True, color=K.NAVY)})

    K.tb(sl, 0.4, 4.55, 7.4, 0.35,
         [[("Test applied to all four formats: does the format fill the room it books, at what relative cost?", False, K.GREY)]],
         size=10)

    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Interdisciplinary seminars: 93 attendees, slightly over capacity, low-medium relative cost, so the format is proven and the room is the only cap",
        "Industry talks: 70 and 60 attendees, both above the 50-seat room MADS books, low relative cost, so demand exceeds the venue",
        "Partnership ushering: 3,500 students reached at near-zero programming cost, the highest reach of any format MADS touches",
        "Research competition: 85 sign-ups against 14 participants, an 84% drop-off (100 - 84 = 16% participation), the only format with a measured conversion leak",
        "Two events hit full capacity at 50 and 40, so the best-performing formats are capped by venue booking, not by student interest",
    ], size=11, head="What the four formats show")

    K.sowhat(sl, "So what: defend and scale the three formats that fill rooms, and gate the research competition behind staged milestones before it gets more budget.")

def slide_06(prs, F):
    """Page 6 of 7: risk matrix. What could go wrong with the 2027 plan."""
    sl = K.frame(
        prs,
        "Beltone's 3,500 is partner venue, not MADS-owned; the 50/40 rooms cap the best events; the research leak worsens if scaled unfixed",
        "Source: MADS 2025-26 event report (Report 1.docx): Beltone AI Hackathon ushering, over 3,500 students; "
        "Society of Actuaries Regional Symposium, over 200 attended; Curve Stitching Workshop, 50 (full capacity); "
        "GAP Workshop, 40 (full capacity); MADS Research Competition, 85 signed up, 14 participants; "
        "Board Game Night #2, 15; MADS Study Cafe, 20; CineMADS, 25. "
        "Drop-off = (85 - 14) / 85 = 84%. Free-event no-show benchmark 40-60%: knvilabs.com, "
        "What Is the No-Show Rate? Definition, Formula & 2026 Benchmarks, 24 Oct 2026.",
        6, 7)

    # ---- Exhibit: 2x2 risk matrix (likelihood x impact), four named risks ----
    K.library(sl, "matrix_framework", [
        ("Beltone does not repeat: reach falls back to 200+",
         "Likelihood: medium (partner decision, not MADS's). Impact: high. "
         "MADS ushering reached 3,500 (Beltone AI Hackathon); largest MADS-owned event drew 200+ (SOA Regional Symposium). "
         "Mitigation: book 2-3 partnership ushering slots per year, not one."),
        ("50 and 40 rooms cap the best events",
         "Likelihood: high (already binding). Impact: medium. "
         "Curve Stitching Workshop hit 50 (full capacity) and GAP Workshop hit 40 (full capacity); "
         "Industry Talks drew 60 and 70, above the room. Mitigation: book larger venues for the top formats."),
        ("Research leak worsens if scaled unfixed",
         "Likelihood: high (structural, multi-month gap to Spring 2026 presentations). Impact: high. "
         "85 signed up, 14 participated: 84% drop-off, against a 40-60% free-event no-show benchmark. "
         "Mitigation: staged milestones before any scale-up."),
        ("Cut target: 2 of 3 socials on the 15-25 band",
         "Likelihood: low (decision is MADS's). Impact: low. "
         "Board Game Night #2 drew 15, MADS Study Cafe 20, CineMADS 25. "
         "Mitigation: merge into one social format, redirect budget to flagships."),
    ], box=(0.4, 1.45, 7.4, 4.5))

    # ---- Supporting evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Beltone's 3,500 is partner venue, not MADS-owned: MADS ushered at Beltone's AI Hackathon 2nd Edition, "
        "which drew over 3,500 students; MADS's largest owned event, the SOA Regional Symposium, drew over 200. "
        "If Beltone does not repeat, reach falls back to 200+.",
        "The 50 and 40 full-capacity rooms cap the best events: Curve Stitching Workshop hit 50 (full capacity) "
        "and GAP Workshop hit 40 (full capacity), while Industry Talks drew 60 and 70, above the room. "
        "Venue booking, not demand, is the binding constraint.",
        "The research competition is the only event with a measured conversion leak: 85 signed up, 14 participated, "
        "an 84% drop-off (100 - 84 = 16% participation rate), against a 40-60% free-event no-show benchmark. "
        "Scaling it without staged milestones makes the leak worse.",
        "Cut target: 2 of 3 social formats sit on the 15-25 attendance band. Board Game Night #2 drew 15, "
        "MADS Study Cafe 20, CineMADS 25. Merging them into one format frees budget for the flagships.",
    ], size=13, head="What could go wrong with the 2027 plan")

    K.sowhat(sl, "So what: the 2027 plan's reach depends on a partner MADS does not control, so book 2-3 ushering slots, "
                "move the top formats to larger rooms, and fix the research milestones before scaling it.")

def slide_07(prs, F):
    # ---- figures, copied from the facts (no F reads) ----
    seminar = 93            # math-music seminar, slightly over capacity
    talk1, talk2 = 60, 70   # Industry Talk #1 and #2
    hack_reach = 3500       # Beltone AI Hackathon, MADS ushered
    owned_max = 200         # largest MADS-owned event
    signups, participants, final_att = 85, 14, 40
    drop = round((signups - participants) / signups * 100)   # 84%
    conv = 100 - drop                                        # 16%
    bgn1, bgn2 = 35, 15
    socials = [bgn2, 20, 25]
    social_avg = round(sum(socials) / len(socials))          # 20
    owned_spread = seminar - bgn2                            # 78
    reach_gap = hack_reach - owned_max                       # 3,300
    social_decline = bgn1 - bgn2                             # 20

    sl = K.frame(prs,
                 "Fund the four formats that fill rooms and cut the 15-25 socials, so the 2027 calendar scales the 93, 60/70 and 3,500-reach events",
                 "Source: MADS 2025-26 event report (Report 1.docx); free-event no-show benchmark: knvilabs.com, 24 Oct 2026",
                 7, 7)

    # ---- exhibit: 2027 calendar decisions, one row per format ----
    rows = [
        ["Format", "2025-26 evidence", "2027 decision"],
        ["Interdisciplinary seminar", "93 attendees, slightly over capacity", "Scale: book a larger room"],
        ["Industry talks", "60 and 70 attendees, above room capacity", "Scale: larger venue, 2 per term"],
        ["Partnership ushering", "3,500 students reached, near-zero programming cost", "Scale: 2-3 slots per year"],
        ["Research competition", "85 signed up, 14 participated, 84% drop-off", "Redesign: staged milestones"],
        ["Recurring socials", "15, 20 and 25 attendees; Board Game Night fell 35 to 15", "Cut or merge"],
    ]
    K.table(sl, 0.4, 1.45, 7.4, [2.05, 3.05, 2.30], rows, rowh=0.62, size=12,
            hl={4}, align_right_from=None,
            fmt={(4, 0): dict(bold=True, color=K.ACC),
                 (4, 2): dict(bold=True, color=K.ACC),
                 (0, 0): dict(bold=True), (0, 1): dict(bold=True), (0, 2): dict(bold=True)})

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.0, 1.45, 4.9, 4.5, [
        "Scale the three formats that fill rooms: the seminar drew 93 (over capacity), the industry talks 60 and 70, both above the room",
        "Scale partnership ushering: 3,500 students reached at near-zero programming cost, 3,300 more than the largest MADS-owned event (200)",
        "Redesign the research competition before scaling: 85 signed up, 14 participated, an 84% drop-off (16% conversion), against 34-60% no-show for free events",
        "Cut or merge the recurring socials: Board Game Night fell from ~35 to 15, and the other socials drew 20 and 25, an average of 20",
        "Owned-event spread is 78 attendees (93 minus 15), so budget follows format, not the number of events",
    ], size=12, head="What to do in 2027")

    K.sowhat(sl, "So what: fund four flagship formats (seminar, industry talks, partnership ushering, redesigned competition) and cut the 15-25 socials; the 50 and 40 full-capacity rooms, not demand, cap the best events.")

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
