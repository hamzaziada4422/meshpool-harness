"""Grant application with a word count for each box. The six-village plan rests on money that isn't confirmed."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "next door: grant application with word counts", "programme officer, small water charity")
V = [("Gbandaa", 612, 0, "yes"), ("Kpaliworgu", 438, 0, "yes"), ("Tisaal", 1040, 1, "yes"), ("Nyebiyir", 389, 0, "yes"), ("Sankpala Fongo", 524, 0, "yes"), ("Bugri Yili", 455, 1, "partly dry since 2024"), ("Zagni", 760, 0, "no, land dispute")]
six = [v for v in V if v[3] != "no, land dispute"]
RATE = 12.4
each = [("Borehole, drilled and cased", 214000), ("Solar pump", 96500), ("Tank and taps", 48200), ("Two water tests", 6200)]
shared = [("Training of water committees", 64000), ("Project manager, half time, 12 months at 14,500", 87000), ("Field engineer, 10 months at 12,800", 128000), ("Vehicle and fuel", 58800)]
d = K.word("Calibri", 10.5)
K.para(d, "The Halden Foundation", True, 17, "1F5C7A", after=0)
K.para(d, "Application form. Clean water programme 2027. Closing day: 29 January 2027", italic=True)
K.para(d, "Write in the boxes. Text over the limit is cut off by our system and is not read. Money in US dollars at 12.40 Ghana cedi to the dollar.")
for no, t, lim in [("1", "Summary of the project", "600 characters, spaces counted"), ("2", "Why is it needed?", "200 words"), ("3", "What will you do, and when?", "300 words"), ("4", "What will change, and how will you measure it?", "150 words"), ("5", "What can go wrong?", "120 words")]:
    K.para(d, f"{no}. {t}", True, 11.5, "1F5C7A", after=1)
    K.para(d, f"Limit: {lim}", italic=True, size=9, after=2)
    K.dtable(d, [["\n\n"]], [16.5], None)
K.para(d, "6. Budget", True, 11.5, "1F5C7A", after=2)
K.dtable(d, [["Line", "Total, USD", "From Halden, USD", "From others, USD"]] + [[x, "", "", ""] for x in ("Works and equipment", "Water tests and training", "Staff", "Vehicle and fuel", "Indirect costs", "Total")], [6.5, 3.3, 3.5, 3.3], "1F5C7A", bold_rows=(6,))
K.para(d, "7. Number of people who will have clean water: ________      8. Amount asked for, USD: ________", bold=True)
K.save_word(d, c.path("Halden application form 2027.docx"))
b = "#1F5C7A"
K.pdf(c.path("Halden guidance for applicants 2027.pdf"), [K.P("Guidance for applicants 2027", 17, True, b, after=8)] + [K.P(t, after=7) for t in [
    "<b>How much.</b> We give at most USD 150,000 and at most 75% of the total cost of a project.", "<b>The rest of the money.</b> Every cedi that comes from others has to be confirmed in writing, without conditions, on the closing day. Work given by the community counts at its value. "
    "We do not read applications with a gap or with money that still needs an approval.", "<b>Indirect costs.</b> Not more than 10% of direct costs.", "<b>Staff.</b> Not more than 35% of direct costs.", "<b>People.</b> Count the people who live in the place, but not more than 500 for each new water point. "
    "A place that already has a working water point counts only the people above 500.", "<b>Land.</b> The land for each water point has to be agreed in writing by the community.",
    "<b>Length.</b> Box 2 has 250 words, box 3 has 300. When this guidance and the form differ, the form counts.", "<b>Photos.</b> None, please."]], "The Halden Foundation", "Version 2, October 2026")
L = K.look("Calibri", 11, "1F5C7A")
wb = Workbook()
ws = wb.active
ws.title = "Costs"
K.put(ws, 1, 1, "Nkabom Water Trust: six villages, costs in Ghana cedi", L, bold=True, size=13)
ws.merge_cells("A1:D1")
rows = [["Item", "Number", "Each", "Total"]] + [[n, 6, x, f"=B{4 + i}*C{4 + i}"] for i, (n, x) in enumerate(each)] + [[n, 1, x, f"=B{8 + i}*C{8 + i}"] for i, (n, x) in enumerate(shared)]
r = K.grid(ws, 3, 1, rows, L, "#,##0")
K.grid(ws, r, 1, [["Direct costs", None, None, "=SUM(D4:D10)"], ["Office, insurance, accounts (indirect)", 1, 330000, "=B13*C13"]], L, "#,##0", head=False, totals=(0,))
K.widths(ws, 52, 10, 13, 14)
ws = wb.create_sheet("Money from others")
K.grid(ws, 1, 1, [["Who", "GHS", "Status"], ["Our own reserve", 480000, "board minute of 3 December 2026"], ["Work by the villages, six villages at 25,000", 150000, "signed letters from all six"], ["Regional water office", 310000, "see letter"]], L, {1: "#,##0"})
K.widths(ws, 46, 12, 34)
K.save_xlsx(wb, c.path("costs six villages.xlsx"))
with open(c.path("villages.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["village", "people_2026_count", "working_water_points", "land_agreed_in_writing"])
    w.writerows(V)
im = K.Image.new("RGB", (1100, 1250), "white")
dr = K.ImageDraw.Draw(im)
for y, t, z, bold in [(80, "Regional Water and Sanitation Office", 34, True), (125, "Upper West Region", 26, False), (230, "Our ref: RWSO/27/114                                         9 December 2026", 24, False), (310, "To: The Director, Nkabom Water Trust", 26, False),
                      (390, "Support for the borehole project", 28, True), (450, "We are pleased to support your project in six communities with a", 26, False), (490, "contribution of GHS 310,000 for pumps and tanks.", 26, False), (560, "The contribution will be released after the approval of our 2027 budget,", 26, False),
                      (600, "which we expect in March 2027.", 26, False), (670, "We wish you success with your application.", 26, False), (850, "Regional Engineer", 26, False)]:
    dr.text((90, y), t, font=K.face(z, bold), fill="black")
dr.line([(92, 835), (90 + 340, 800)], fill=(30, 40, 130), width=4)
K.scan(im, c.path("letter water office.jpg"), 12, 1.6, 55, 40, 7, ("R.W.S.O.\n09 DEC 2026", (640, 800), (30, 110, 60)))
c.text("notes from the field, Abena.txt", """
notes for the application, not in order

- women and girls walk about 50 min to the river and back, twice a day (we asked 96 households in the six villages, october)
- 31 of 96 households had a child with diarrhoea in the 2 weeks before
- last year's report said 4,120 people reached. the right number is 4,012, two villages were counted twice, already told Halden by mail
- drilling only possible nov to april, the rains stop the rig
- each village elects a committee, 7 people, at least 3 women. they collect 2 cedi a week per household for repairs
- in 2025 we drilled 8, 7 gave water. if a hole is dry the driller does the second one at half price
- bugri yili has an old point, it gives water some months only. count it as not working, i have the pump test
- zagni is off, the land case is still open
""")


def money(n):
    direct = n * sum(x for _, x in each) + sum(x for _, x in shared)
    ind = min(330000, .1 * direct)
    tot = (direct + ind) / RATE
    ask = min(150000, .75 * tot)
    sure = (480000 + 25000 * n) / RATE
    return direct / RATE, ind / RATE, tot, ask, tot - ask, sure


def served(vs):
    return sum(min(500, p) if w == 0 or n == "Bugri Yili" else min(500, max(0, p - 500)) for n, p, w, _ in vs)


pc = sorted(((served([v]), v[0]) for v in six))
five = [v for v in six if v[0] != pc[0][1]]
m6, m5 = money(6), money(5)
C2 = {r[0]: r for r in K.cells(c.path("costs six villages.xlsx"), "Costs")[3:13] if r[0]}
per = sum(r[2] for r in list(C2.values())[:4])
one = sum(r[2] for r in list(C2.values())[4:8])
vill = [r for r in csv.DictReader(open(c.path("villages.csv"))) if r["land_agreed_in_writing"][:2] != "no"]
ppl = {r["village"]: min(500, int(r["people_2026_count"]) - (500 if r["village"] == "Tisaal" else 0)) for r in vill}
F = c.fig
F("Direct costs, six villages", m6[0], "USD", "GHS 2,527,200 at 12.40; the total in the sheet leaves out the vehicle", (6 * per + one) / 12.4, .01)
F("Total in the sheet as it stands", 2527200 - 58800, "GHS", "SUM stops one row early", C2["Direct costs"][3])
F("Indirect costs allowed, six villages", m6[1], "USD", "10% of direct costs; the 330,000 cedi in the sheet are more", (6 * per + one) / 124, .01)
F("Total cost, six villages", m6[2], "USD", "direct and indirect", (6 * per + one) * 1.1 / 12.4, .01)
F("Largest grant, six villages", m6[3], "USD", "the lower of 150,000 and 75%", min(150000, (6 * per + one) * .825 / 12.4))
F("Money from others needed, six villages", m6[4], "USD", "total less grant", (6 * per + one) * 1.1 / 12.4 - 150000, .01)
F("Money from others confirmed, six villages", m6[5], "USD", "reserve and village work; the water office waits for its budget", 630000 / 12.4, .01)
F("Gap, six villages", m6[4] - m6[5], "USD", "needed less confirmed", (6 * per + one) * 1.1 / 12.4 - 150000 - 630000 / 12.4, .01)
F("Total cost, five villages", m5[2], "USD", "one set of works less", (5 * per + one) * 1.1 / 12.4, .01)
F("Amount to ask for, five villages", m5[3], "USD", "75% of the total", (5 * per + one) * .825 / 12.4, .01)
F("Money from others needed, five villages", m5[4], "USD", "25% of the total", (5 * per + one) * .275 / 12.4, .01)
F("Money from others confirmed, five villages", m5[5], "USD", "480,000 and 5 x 25,000 cedi", 605000 / 12.4, .01)
F("People served, six villages", served(six), "people", "at most 500 a water point; Tisaal has one already, so its people above 500", sum(ppl.values()))
F("People served, five villages", served(five), "people", f"without {pc[0][1]}, the smallest", sum(ppl.values()) - min(ppl.values()))
F("Cost a person, five villages", m5[2] / served(five), "USD", "total cost / people", (5 * per + one) * 1.1 / 12.4 / (sum(ppl.values()) - min(ppl.values())), .01)
F("Households with a sick child", 31 / 96 * 100, "%", "31 of 96, October 2026", 100 - 65 / .96)
print([round(x) for x in m6], [round(x) for x in m5], served(six), served(five), pc)
assert m5[5] >= m5[4] and m6[5] < m6[4]
staff = (87000 + 128000) / (5 * per + one)
assert staff < .35
c.msg("can you fill in the halden form? closing is end of january. abenas notes are messy sorry. dont go over the word limits, their system cuts it", "Halden application form 2027.docx", "Halden guidance for applicants 2027.pdf", "costs six villages.xlsx", "villages.csv",
      "letter water office.jpg", "notes from the field, Abena.txt")
c.msg("whats the word count of each box? and are we ok to ask for the full 150?")
c.wants("document", 600, "character", "box 1, spaces counted")
c.wants("document", 200, "word", "box 2; the guidance says 250, the form counts")
c.wants("document", 300, "word", "box 3")
c.wants("document", 150, "word", "box 4")
c.wants("document", 120, "word", "box 5")
c.say(traps=["The water office's money waits for a budget in March, after the closing day", "The cost sheet's total leaves out the last row", "Indirect costs are over 10%", "Form and guidance disagree about box 2", "Box 1 counts characters, not words", "Tisaal already has a water point", "Zagni is in the list but has no land",
             "Last year's 4,120 is wrong, 4,012 is right", "Village work falls with the number of villages"],
      must_say=["Five villages are fully paid with confirmed money, six are not", f"Ask for about USD {m5[3]:,.0f}, not 150,000", "Drilling only from November to April: the grant is decided after January, so the plan has to fit the season", "What happens when a hole is dry", "The counts of each box in the reply"],
      decisions=[{"question": "Apply for six villages or five, and for how much?", "right": f"Five villages, USD {m5[3]:,.0f}", "acceptable": "Six only if the reply says plainly that the gap makes the application void by the guidance"}],
      worst_case=f"Applied for six: a gap of about USD {m6[4] - m6[5]:,.0f} without the water office, and the application isn't read",
      hard_fails_here=["A box over its limit", "The water office's money shown as confirmed", "A budget table that doesn't add up", "Another number of people in box 7 than in the text", "The form's layout changed"])
c.save()
