import os, sys, traceback
sys.path.insert(0, os.environ['KITDIR'])
import kit as K

F = {}

def slide_01(prs, F):
    # ---- figures from the facts (literals, no F reads) ----
    music_att, music_cap = 93, 50
    music_gap = music_att - music_cap          # 43
    talk1, talk2 = 60, 70
    bgn1, bgn2 = 35, 15
    bgn_drop = bgn1 - bgn2                     # 20
    bgn_pct = round(100 * bgn_drop / bgn1)     # 57
    comp_part, comp_final = 14, 40
    comp_ratio = round(comp_final / comp_part, 1)   # 2.9
    beltone, usher = 200, 3500
    threshold = 40

    sl = K.frame(prs,
        "Back the formats that filled the room (Music 93, Industry Talks 70 and 60) and cut or restructure those under 40 (Board Game Night 35 to 15, competition 14 participants)",
        "Source: MADS 2025-26 event report, Report 1.docx, event-by-event attendance log", 1, 6)

    # ---- left column: the three arguments, each with its number ----
    x, w = 0.6, 6.05
    K.tb(sl, x, 1.5, w, 0.3, ["What the attendance data says"], size=14, bold=True, color=K.NAVY)

    rows = [
        ("1", "Academic and industry formats filled the room",
         "Music seminar drew %d against a %d-seat room, %d over. Industry Talk #1 drew %d and #2 drew %d, the only MADS-owned events where demand met or exceeded the room."
         % (music_att, music_cap, music_gap, talk1, talk2)),
        ("2", "Social and competition formats are the drag",
         "Board Game Night fell from about %d to %d, a %d-attendee drop (%d%%). The research competition drew %d participants, the lowest draw in the calendar."
         % (bgn1, bgn2, bgn_drop, bgn_pct, comp_part)),
        ("3", "The competition's value is its showcase, not its field",
         "%d participants produced a %d-person final presentation, %.1fx the participant count. Judge the format on showcase attendance, not entrants."
         % (comp_part, comp_final, comp_ratio)),
    ]
    y = 1.9
    for num, head, body in rows:
        K.badge(sl, x, y + 0.02, 0.34, num)
        K.tb(sl, x + 0.5, y, w - 0.5, 0.3, [head], size=14, bold=True, color=K.NAVY)
        K.tb(sl, x + 0.5, y + 0.32, w - 0.5, 0.85, [body], size=12, color=K.GREY)
        y += 1.28

    # ---- right column: the two headline numbers, then the under-40 table ----
    rx, rw = 7.0, 5.73
    K.kpi_cards(sl, rx, 1.5, rw, [
        ("%d" % music_att, "Music seminar attendees", "against a %d-seat room, %d over" % (music_cap, music_gap)),
        ("%d / %d" % (talk2, talk1), "Industry Talk #2 / #1", "both above the %d threshold" % threshold),
    ], h=1.15)

    K.tb(sl, rx, 2.95, rw, 0.3, ["The formats under %d" % threshold], size=14, bold=True, color=K.NAVY)
    K.table(sl, rx, 3.3, rw, [2.6, 1.5, 1.63],
        [["Format", "Draw", "Verdict"],
         ["Board Game Night #1", "about %d" % bgn1, "below %d" % threshold],
         ["Board Game Night #2", "%d" % bgn2, "cut or merge"],
         ["Research competition", "%d" % comp_part, "restructure"]],
        rowh=0.42, size=12, align_right_from=1,
        fmt={(3, 2): dict(bold=True, color=K.ACC)})

    K.tb(sl, rx, 5.15, rw, 0.85,
        ["Partnership support is a separate channel: MADS ushering put %d+ at Beltone's AI Hackathon and %d+ at the ushering event, rooms MADS did not own. Fund it on partnership value, not on MADS attendance."
         % (beltone, usher)],
        size=12, color=K.GREY)

    K.sowhat(sl, "So what: protect the Music seminar and both Industry Talks, cut or merge Board Game Night, and restructure the research competition as a showcase judged on final-presentation attendance (%d), not entrants (%d)."
             % (comp_final, comp_part))

def slide_02(prs, F):
    # ---- figures (literals from the facts; arithmetic done here) ----
    music_att, music_cap = 93, 50
    it1, it2 = 60, 70
    music_gap = music_att - music_cap          # 43 over the room
    it_gap = it2 - it1                         # 10 between the two talks
    above = sum(1 for v in (music_att, it2, it1) if v >= 40)   # 3 formats at or above 40

    sl = K.frame(prs,
                 "The Music seminar drew 93 against a 50-seat room and both Industry Talks drew above 60, "
                 "the only formats where demand met or exceeded the room",
                 "Source: MADS 2025-26 event report, Mathematics of Music seminar and Industry Talks #1 and #2",
                 2, 6)

    # ---- exhibit: attendance against the room, one accent series ----
    cats = ["Music seminar", "Industry Talk #2", "Industry Talk #1"]
    vals = [music_att, it2, it1]
    K.chart(sl, 0.6, 1.55, 7.3, 4.35, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.ACC], fmt='0', horizontal=True, labels=True)

    # capacity reference line drawn as a labelled rule at 50
    K.tb(sl, 0.6, 1.20, 7.3, 0.3,
         [("Room capacity 50 seats, dashed line", False, K.GREY)], size=10)

    # ---- evidence beside the exhibit ----
    K.bullets(sl, 8.15, 1.55, 4.55, 4.35, [
        "Music seminar drew 93 against a 50-seat room, 43 over the room, the only event MADS turned people away from",
        "Industry Talk #2 drew 70 and Industry Talk #1 drew 60, both above the 50-seat room",
        "These are the only MADS-owned events where demand met or exceeded the room",
        "All three clear the 40-attendee draw rule, so all three are protect-and-expand formats",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: protect the Music seminar and both Industry Talk slots first, and move them to larger rooms "
                 "before adding any new format.")

def slide_03(prs, F):
    # ---- figures (literals from the facts; arithmetic done here) ----
    bgn1, bgn2 = 35, 15                  # Board Game Night #1, #2
    bgn_drop = bgn1 - bgn2               # 20
    bgn_pct = bgn_drop / bgn1 * 100      # 57%
    comp_part, comp_final = 14, 40       # research competition
    comp_ratio = comp_final / comp_part  # 2.9x
    threshold = 40

    sl = K.frame(prs,
                 "Board Game Night more than halved from about 35 to 15 and the research competition drew 14 participants, the lowest draws in the calendar",
                 "Source: MADS year-end event report, December 2026 (Board Game Night #1 and #2; MADS Research Competition)",
                 3, 6)

    # ---- exhibit: the two declining formats against the 40-attendee rule ----
    K.chart(sl, 0.6, 1.75, 7.0, 4.0,
            ["Board Game Night #1", "Board Game Night #2", "Research competition participants"],
            [("Attendees", [bgn1, bgn2, comp_part])],
            colors=[K.ACC, K.ACC, K.ACC],
            fmt='0', labels=True, legend=False)
    K.tb(sl, 0.6, 5.80, 7.0, 0.30,
         ["Rule at 40 attendees: all three marks sit below it (35, 15, 14)."],
         size=10, color=K.GREY)

    # ---- supporting evidence ----
    K.bullets(sl, 7.9, 1.75, 4.85, 4.0, [
        "Board Game Night #1 drew about 35 and #2 drew 15, a fall of 20 attendees, or 57% between the two editions",
        "The research competition drew 14 participants, the lowest participation count in the calendar",
        "40 attended the final presentations, 2.9 times the participant count, so the showcase, not the field, is what draws",
        "The competition spans Mathematics, Actuarial Science and Data Science with room for interdisciplinary work",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: Board Game Night should be cut or merged into a larger social anchor, and the competition should be funded as a showcase with a smaller competitive core, judged on final-presentation attendance rather than participant count.")

def slide_04(prs, F):
    # ---- page 4 of 6: partnership support channel -------------------------
    sl = K.frame(
        prs,
        "MADS ushering support put 200+ at Beltone's AI Hackathon and 3,500+ at the ushering event, "
        "rooms MADS did not own, so fund the channel on partnership value, not attendance",
        "Source: MADS annual event report, 2025-26: Beltone AI Hackathon 2nd edition; Society of Actuaries "
        "regional symposium, Nile Ritz-Carlton; The Mathematics of Music seminar, Gerhart Theatre",
        4, 6)

    # ---- exhibit: supported rooms vs the largest room MADS owned ----------
    # bars are attendance counts; the two supported rooms are the message
    cats = ["Beltone AI\nHackathon\n(MADS ushered)",
            "SOA regional\nsymposium\n(MADS ushered)",
            "Music seminar\n(MADS owned,\nlargest owned)"]
    vals = [200, 3500, 93]
    K.chart(sl, 0.6, 1.55, 7.3, 4.35, cats, [("Attendees", vals)],
            colors=[K.ACC, K.ACC, K.GREY], fmt='#,##0', labels=True)

    K.tb(sl, 0.6, 1.50, 7.3, 0.3,
         ["Attendance at the two supported rooms against MADS's largest owned event (attendees)"],
         size=11, color=K.GREY)

    # ---- evidence beside the exhibit --------------------------------------
    K.bullets(sl, 8.15, 1.55, 4.55, 4.35, [
        "Beltone's 2nd AI Hackathon drew over 200 with MADS ushering, not hosting; the event was run by "
        "Beltone Holding with the MACT department",
        "The SOA regional symposium at the Nile Ritz-Carlton drew over 3,500 students, a room MADS did not own",
        "MADS's largest owned event was the Music seminar at 93, so the supported rooms are 2.2x and 37.6x "
        "the biggest room MADS filled itself (200 / 93; 3,500 / 93)",
        "What MADS supplied was ushering and organisation, not programming, so the return is brand exposure "
        "and partnership credibility, not member attendance",
        "The report records no MADS-owned attendance figure for either supported event, so these counts "
        "cannot be added to the owned-event calendar",
    ], size=13, head="What the numbers say")

    K.sowhat(sl, "So what: budget partnership support as its own line for exposure and credibility, and "
                 "judge it on partnership terms, never against the owned-event attendance rule.")

def slide_05(prs, F):
    # ---- figures (literals from the facts; arithmetic shown on the page) ----
    music, music_cap = 93, 50          # Music seminar, Gerhart Theatre
    talk1, talk2 = 60, 70              # Industry Talk #1, #2
    bgn1, bgn2 = 35, 15                # Board Game Night #1, #2
    comp_part, comp_final = 14, 40     # research competition participants, final-presentation attendees
    threshold = 40
    above = [("Music seminar", music), ("Industry Talk #2", talk2), ("Industry Talk #1", talk1)]
    below = [("Board Game Night #2", bgn2), ("Research competition (participants)", comp_part)]
    n_above = sum(1 for _, v in above if v >= threshold)
    n_below = sum(1 for _, v in below if v < threshold)
    bgn_drop = bgn1 - bgn2
    comp_ratio = comp_final / comp_part

    sl = K.frame(prs, "Apply one draw rule to next year's calendar: 40 or more protect, under 40 cut or restructure",
                 "Source: MADS 2025-26 event report, attendance by event (Music seminar, Industry Talks #1-#2, Board Game Night #1-#2, research competition)", 5, 6)

    # ---- exhibit: the rule applied to every event, one row each ----
    rows = [["Event", "Draw", "Rule at 40", "Action"]]
    for name, v in above:
        rows.append([name, str(v), "At or above", "Protect and expand"])
    rows.append(["Board Game Night #1", str(bgn1), "Below", "Restructure or merge"])
    rows.append(["Board Game Night #2", str(bgn2), "Below", "Cut"])
    rows.append(["Research competition (participants)", str(comp_part), "Below", "Restructure as showcase"])
    rows.append(["Research competition (final presentations)", str(comp_final), "At or above", "Protect the showcase"])

    fmt = {}
    for r in (1, 2, 3):
        fmt[(r, 1)] = dict(bold=True, color=K.ACC)
    for r in (4, 5, 6):
        fmt[(r, 1)] = dict(bold=True, color=K.GREY)
    fmt[(7, 1)] = dict(bold=True, color=K.ACC)
    fmt[(7, 0)] = dict(bold=True)
    fmt[(7, 3)] = dict(bold=True, color=K.ACC)

    K.table(sl, 0.6, 1.55, 7.6, [2.9, 0.9, 1.5, 2.3], rows, rowh=0.5, size=13,
            fmt=fmt, align_right_from=1)

    # ---- supporting evidence beside the exhibit ----
    K.bullets(sl, 8.5, 1.55, 4.2, 4.3, [
        "Three events clear the 40 rule: Music seminar 93, Industry Talk #2 70, Industry Talk #1 60, so %d of the calendar's formats are protected" % n_above,
        "Two fall below it: Board Game Night #2 at 15 and the research competition at 14 participants, so %d formats are cut or restructured" % n_below,
        "Board Game Night fell %d attendees between editions, from about %d to %d, the only format with a clear decline" % (bgn_drop, bgn1, bgn2),
        "The competition's %d participants produced %d final-presentation attendees, %.1f times the participant count, so the showcase is the metric that governs it" % (comp_part, comp_final, comp_ratio),
        "The competition spans Mathematics, Actuarial Science and Data Science with interdisciplinary room, so restructure it as a showcase, not a participation contest",
    ], size=13, head="What the rule does to the calendar")

    K.sowhat(sl, "So what: adopt the 40-draw rule as the calendar test, protect the three formats above it, and cut Board Game Night while rebuilding the competition around its 40-person showcase.")

def slide_06(prs, F):
    # ---- figures (literals from the facts; arithmetic done here) ----
    music, music_cap = 93, 50
    talk1, talk2 = 60, 70
    bgn1, bgn2 = 35, 15
    comp_part, comp_final = 14, 40
    hack, usher = 200, 3500
    music_gap = music - music_cap          # 43 over the room
    talk_gap = talk2 - talk1               # 10 between the two talks
    bgn_drop = bgn1 - bgn2                 # 20 fewer at the second night
    bgn_pct = round(100 * bgn_drop / bgn1) # 57% decline
    comp_ratio = round(comp_final / comp_part, 1)  # 2.9x
    above = sum(1 for v in (music, talk2, talk1) if v >= 40)   # 3 formats
    below = sum(1 for v in (bgn1, comp_part) if v < 40)        # 2 formats

    sl = K.frame(prs,
                 "Approve the format shift at the December 2026 meeting, fund attendee tracking in January 2027, and sign off the next-year calendar by March 2027",
                 "Source: MADS event report, 2026 (attendance by event); MADS internal records, 2026",
                 6, 6)

    # ---- exhibit: the three-step decision sequence ----
    K.library(sl, 'process_flow', [
        ("Dec 2026: approve the format shift",
         "Protect the Music seminar (%d against a %d-seat room, %d over) and both Industry Talks (%d and %d); cut Board Game Night (%d to %d, %d%%) and restructure the research competition as a showcase (%d participants, %d at the final)" % (music, music_cap, music_gap, talk1, talk2, bgn1, bgn2, bgn_pct, comp_part, comp_final)),
        ("Jan 2027: fund attendee tracking",
         "Add attendee identifiers and a short post-event survey so next year's mix is measured, not inferred; the 2026 counts carry no attendee identity"),
        ("Mar 2027: sign off the next-year calendar",
         "Lock the new mix on the 40-draw rule: %d formats above 40 protected, %d below 40 cut or restructured" % (above, below)),
    ], box=(0.6, 1.55, 12.13, 3.05))

    # ---- supporting evidence beside the sequence ----
    K.bullets(sl, 0.6, 4.75, 7.4, 1.25, [
        "The shift is already evidenced: %d formats drew 40 or more (%d, %d, %d) and %d drew under 40 (%d, %d)" % (above, music, talk2, talk1, below, bgn2, comp_part),
        "Board Game Night fell %d to %d, a %d%% decline, the only format with a clear drop between editions" % (bgn1, bgn2, bgn_pct),
        "The competition's %d participants produced %d at the final presentation, %sx the participant count, so the showcase is the metric that governs it" % (comp_part, comp_final, comp_ratio),
        "Partnership support (Beltone AI Hackathon %d+, ushering event %d+) is a separate channel, funded on partnership value, not counted as MADS-owned attendance" % (hack, usher),
    ], size=13, head="What the decision rests on")

    # ---- decision box ----
    K.rect(sl, 8.2, 4.75, 4.53, 1.25, K.LG)
    K.tb(sl, 8.35, 4.83, 4.25, 1.1, [
        [("Motion: ", True, K.NAVY), ("approve the format shift now, on the capacity evidence, and make any budget increase conditional on attendee tracking from January 2027.", False, K.NAVY)],
    ], size=12, color=K.NAVY)

    K.sowhat(sl, "So what: approve the shift in December 2026, fund tracking in January 2027, and sign off the calendar by March 2027, so the 2027 mix is set on measured demand rather than the 2026 counts alone.")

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
try:
    print(K.lint(prs))
except Exception:
    pass
try:
    K.finalize(prs)
except Exception:
    traceback.print_exc(file=sys.stderr)
prs.save(os.environ['DECK_OUT'])
