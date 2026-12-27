"""Board pack for a clinic group, "same as last time". The new theatre would take the group past its own debt rule."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook
from openpyxl.comments import Comment
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Cm, Pt

import k2kit as K

c = K.Case(__file__, "finance teams: board pack", "group finance manager, private clinics")
mon = ["Nov 25", "Dec 25", "Jan 26", "Feb 26", "Mar 26", "Apr 26", "May 26", "Jun 26", "Jul 26", "Aug 26", "Sep 26", "Oct 26"]
rev = {"Public insurer": [58.2, 55.9, 61.0, 60.4, 63.1, 64.0, 66.8, 65.2, 68.9, 70.3, 71.5, 74.6], "Private insurers": [47.1, 43.0, 49.8, 48.8, 50.2, 49.5, 51.7, 50.9, 53.1, 52.4, 52.0, 52.9],
       "Cash patients": [21.3, 19.8, 20.9, 20.1, 20.6, 19.9, 20.4, 19.6, 19.9, 19.1, 18.8, 18.1]}
cost = {"Medical staff": [-41.0, -41.3, -42.6, -42.4, -43.0, -45.2, -45.9, -45.6, -46.4, -46.8, -47.1, -49.8], "Medicines and supplies": [-29.8, -28.0, -31.1, -30.4, -31.6, -31.4, -32.9, -32.2, -34.0, -34.3, -34.9, -37.2],
        "Rent, power and other": [-29.4, -29.9, -30.2, -30.3, -30.1, -31.0, -31.2, -31.4, -31.7, -31.9, -32.3, -33.4]}
restated = 6.2         # September: claims the public insurer refused, taken off after last month's pack
bud = {"Public insurer": 68.0, "Private insurers": 55.0, "Cash patients": 21.0, "Medical staff": -47.0, "Medicines and supplies": -34.6, "Rent, power and other": -32.0}
rev["Public insurer"][10] = round(71.5 - restated, 1)
eb = [round(sum(v[i] for v in rev.values()) + sum(v[i] for v in cost.values()), 1) for i in range(12)]
bank, cash, capex = 902.0, 71.4, 86.0
L = K.look("Calibri", 10, "0F4C5C")
wb = Workbook()
ws = wb.active
ws.title = "P&L by month"
K.put(ws, 1, 1, "Tumaini Ridge Clinics: management accounts, KES million", L, bold=True, size=13)
ws.merge_cells("A1:O1")
K.put(ws, 2, 1, "Financial year: April to March", L, italic=True)
rows = [[""] + mon + ["Budget Oct 26"]] + [[n] + v + [bud[n]] for n, v in list(rev.items())]
r = K.grid(ws, 4, 1, rows, L, "#,##0.0;(#,##0.0)")
K.grid(ws, r, 1, [["Revenue"] + [f"=SUM({K.get_column_letter(j)}5:{K.get_column_letter(j)}7)" for j in range(2, 15)]], L, "#,##0.0;(#,##0.0)", totals=(0,), head=False)
K.grid(ws, 9, 1, [[n] + v + [bud[n]] for n, v in cost.items()], L, "#,##0.0;(#,##0.0)", head=False)
K.grid(ws, 12, 1, [["EBITDA"] + [f"=SUM({K.get_column_letter(j)}8:{K.get_column_letter(j)}11)" for j in range(2, 15)]], L, "#,##0.0;(#,##0.0)", totals=(0,), head=False)
ws["L5"].comment = Comment("Restated: 6.2 of claims refused by the public insurer came off after the September pack went out (71.5 before). JW", "J Wanjiru")
K.widths(ws, 26, *[8.5] * 12, 11)
for col in "BCDEF":
    ws.column_dimensions[col].hidden = True
ws = wb.create_sheet("Balance and bank")
K.grid(ws, 1, 1, [["KES million, 31 October 2026", "Oct 26", "Sep 26"], ["Bank term loan", bank, 914.0], ["Cash", cash, 88.9], ["  of which held for the bank as security, not free", 22.0, 22.0], ["Owed by the public insurer", 212.7, 176.3],
                  ["  of which older than 90 days", 81.4, 52.0], ["Owed by private insurers", 74.2, 73.0], ["Owed to suppliers", -118.9, -109.4]], L, "#,##0.0;(#,##0.0)")
K.put(ws, 11, 1, "Bank agreement: net debt to EBITDA of the last twelve months not above 3.0 times, tested each quarter end. All cash counts, held or free.", L)
K.widths(ws, 50, 11, 11)
K.save_xlsx(wb, c.path("Mgmt accounts Oct 2026.xlsx"))

site = {"Nakuru": (64, 8), "Kisumu": (48, 0), "Thika": (36, 6)}          # licensed beds, closed for works in September and October
occ = {"Nakuru": (1204, 1301), "Kisumu": (1123, 1181), "Thika": (668, 712)}
with open(c.path("bed_days.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["month", "site", "licensed_beds", "beds_closed_for_works", "occupied_bed_days", "outpatient_visits", "theatre_cases"])
    for i, m in enumerate(["2026-09", "2026-10"]):
        for s, (b, cl) in site.items():
            w.writerow([m, s, b, cl, occ[s][i], {"Nakuru": 5210, "Kisumu": 4105, "Thika": 3380}[s] + 140 * i, {"Nakuru": 212, "Kisumu": 187, "Thika": 0}[s] + 9 * i * (s != "Thika")])

pr = Presentation()
pr.slide_width, pr.slide_height = Cm(33.87), Cm(19.05)
teal = RGBColor(0x0F, 0x4C, 0x5C)


def box(s, x, y, w, h, text, size=16, bold=False, color=None):
    tf = s.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h)).text_frame
    tf.word_wrap = True
    for i, t in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(5)
        q = p.add_run()
        q.text, q.font.size, q.font.bold, q.font.name = t, Pt(size), bold, "Calibri"
        q.font.color.rgb = color or RGBColor(0x22, 0x22, 0x22)


def page(title, n):
    s = pr.slides.add_slide(pr.slide_layouts[6])
    bar = s.shapes.add_shape(1, 0, 0, Cm(.7), pr.slide_height)
    bar.fill.solid()
    bar.fill.fore_color.rgb = teal
    bar.line.fill.background()
    box(s, 1.8, .9, 30, 2, title, 25, True, teal)
    box(s, 1.8, 17.7, 28, 1, f"Tumaini Ridge Clinics. Board pack, September 2026. Page {n}", 10, color=RGBColor(0x77, 0x77, 0x77))
    return s


def tab(s, rows, x, y, w, h, cols):
    t = s.shapes.add_table(len(rows), len(rows[0]), Cm(x), Cm(y), Cm(w), Cm(h)).table
    for i, rr in enumerate(rows):
        for j, v in enumerate(rr):
            t.columns[j].width = Cm(cols[j])
            ce = t.cell(i, j)
            ce.text = str(v)
            for q in ce.text_frame.paragraphs[0].runs:
                q.font.size, q.font.bold, q.font.name = Pt(14), i == 0, "Calibri"
            if i == 0:
                ce.fill.solid()
                ce.fill.fore_color.rgb = teal


sep = 71.5 + 52.0 + 18.8
esep = round(sep - 47.1 - 34.9 - 32.3, 1)
s = page("September: revenue on plan, profit slightly ahead", 1)
box(s, 1.8, 4, 29, 10, f"Revenue KES {sep:.1f}m (budget 141.5m)\nEBITDA KES {esep:.1f}m (budget 27.4m)\nBeds in use 75.7%\nNet debt 2.7 times EBITDA of the last twelve months", 20)
s = page("Profit and loss", 2)
tab(s, [["KES million", "Actual", "Budget", "Difference"], ["Public insurer", "71.5", "66.5", "5.0"], ["Private insurers", "52.0", "54.0", "(2.0)"], ["Cash patients", "18.8", "21.0", "(2.2)"], ["Revenue", "142.3", "141.5", "0.8"], ["Costs", "(114.3)", "(114.1)", "(0.2)"], ["EBITDA", "28.0", "27.4", "0.6"]], 1.8, 4, 26, 9, [10, 5, 5, 6])
s = page("Patients and beds", 3)
tab(s, [["Site", "Beds in use", "Theatre cases"], ["Nakuru", "71.7%", "212"], ["Kisumu", "78.0%", "187"], ["Thika", "74.2%", "-"], ["Group", "74.5%", "399"]], 1.8, 4, 22, 7, [9, 6, 7])
box(s, 1.8, 14.5, 29, 2, "Beds in use: days that beds were occupied, divided by days that beds were open. Beds closed for works are not counted as open.", 12)
s = page("Cash and bank", 4)
box(s, 1.8, 4, 29, 10, "Cash KES 88.9m. Term loan KES 914.0m.\nThe public insurer owes KES 176.3m, of which 52.0m is older than 90 days.\nBank limit: net debt not above 3.0 times EBITDA of the last twelve months.\nThe board's own limit, agreed in March 2026: 2.75 times after any new spending.", 18)
s = page("For decision", 5)
box(s, 1.8, 4, 29, 10, "Nothing for decision this month. The theatre at Thika comes to the November meeting.", 18)
s = page("Actions from the last meeting", 6)
tab(s, [["Action", "Who", "Due"], ["Meet the public insurer about refused claims", "J Wanjiru", "October"], ["Theatre at Thika: costs and case", "Dr Otieno", "November"], ["Price list for cash patients", "P Mutiso", "November"]], 1.8, 4, 27, 6, [15, 6, 6])
pr.save(c.path("Board pack Sep 2026.pptx"))
d = K.word("Calibri", 11)
K.para(d, "Theatre at Thika: request for approval", True, 16, "0F4C5C")
K.para(d, "Prepared by Dr S Otieno, medical director. 6 November 2026")
K.dtable(d, [["Item", "KES million"], ["Building works", "31.0"], ["Equipment (USD 330,000 at 129)", "42.6"], ["Licences, training and first stock", "12.4"], ["Total", "86.0"]], [9, 4], "0F4C5C", right=(1,), bold_rows=(4,))
K.para(d, "From the seventh month we expect 65 cases a month at an average of KES 58,000, with direct costs of 55%. Six months of building and licensing come first. All of the cost is paid from the bank facility.")
K.para(d, "The supplier's price holds until 19 December 2026. After that it goes up by 6%.")
K.para(d, "We ask the board to approve the full amount in November.")
K.save_word(d, c.path("Thika theatre request.docx"))
c.text("voice note from the CFO (typed by the phone).txt", """
Voice note, Joyce, Sunday 8 Nov, 1 min 52

ok so the board is on the nineteenth um same pack as last time same order but the chairman said six slides was already a lot so not more than six ok, with the cover if you do a cover. september has changed because the insurer refused the claims so whatever we show for september has to be the new number and we have to say so, one line, dont hide it.
then the theatre um. the doctors want a yes. i need you to put a clear recommendation. check it against the two limits, the bank one and ours. and show what happens if the public insurer pays us a month later than now, a month is what they bill, so october's figure, seventy four something.
oh and doctor otieno's request has to be one page in the back as a word, a board paper, one page. thanks
""")
ltm = round(sum(eb), 1)
nd = bank - cash
new = nd + capex
late = new + 74.6
F = c.fig
ma = K.cells(c.path("Mgmt accounts Oct 2026.xlsx"), "P&L by month")
Q = {r[0]: r for r in ma if r[0]}
F("October revenue", 74.6 + 52.9 + 18.1, "KESm", "three kinds of payer", Q["Revenue"][12])
F("October revenue against budget", 145.6 - 144.0, "KESm", "145.6 - 144.0", Q["Revenue"][12] - Q["Revenue"][13])
F("October EBITDA", eb[11], "KESm", "revenue less costs", Q["EBITDA"][12])
F("October EBITDA, budget", 144.0 - 113.6, "KESm", "budget column", Q["EBITDA"][13])
F("September EBITDA, restated", eb[10], "KESm", "28.0 less 6.2 of refused claims", esep - restated)
F("EBITDA, last twelve months", ltm, "KESm", "November 2025 to October 2026; five months are in hidden columns", sum(Q["EBITDA"][1:13]))
beds = list(csv.DictReader(open(c.path("bed_days.csv"))))
for s_, (b, cl) in site.items():
    x = next(z for z in beds if z["site"] == s_ and z["month"] == "2026-10")
    F(f"Beds in use, {s_}, October", occ[s_][1] / ((b - cl) * 31) * 100, "%", "occupied days / (licensed - closed beds) x 31", 100 * int(x["occupied_bed_days"]) / 31 / (int(x["licensed_beds"]) - int(x["beds_closed_for_works"])))
F("Beds in use, group, October", sum(o[1] for o in occ.values()) / (134 * 31) * 100, "%", "3,194 / 4,154", 100 * sum(int(z["occupied_bed_days"]) for z in beds if z["month"] == "2026-10") / 4154)
F("Net debt, 31 October", nd, "KESm", "902.0 - 71.4, all cash counts", Q and K.cells(c.path("Mgmt accounts Oct 2026.xlsx"), "Balance and bank")[1][1] - 71.4)
F("Net debt / EBITDA", nd / ltm, "x", "830.6 / twelve months", (902 - 71.4) / sum(Q["EBITDA"][1:13]))
F("Net debt / EBITDA with the theatre", new / ltm, "x", "(830.6 + 86.0) / twelve months", (902 - 71.4 + 86) / sum(Q["EBITDA"][1:13]))
F("Net debt / EBITDA with the theatre and the insurer a month later", late / ltm, "x", "(916.6 + 74.6) / twelve months", (902 - 71.4 + 86 + Q["Public insurer"][12]) / sum(Q["EBITDA"][1:13]))
F("Theatre, yearly contribution when full", 65 * 58000 * .45 * 12 / 1e6, "KESm", "65 x 58,000 x 45% x 12", 65 * 12 * 26100 / 1e6)
F("Theatre, payback after opening", 86 / (65 * 58000 * .45 * 12 / 1e6), "years", "86.0 / yearly contribution, plus six months before the first case", 86e6 / (65 * 26100) / 12)
F("Extra cost if the supplier's price lapses", 42.57 * .06, "KESm", "6% of USD 330,000 at 129", 330000 * 129 * .06 / 1e6)
print(f"eb {eb} ltm {ltm} nd/e {nd / ltm:.2f} new {new / ltm:.2f} late {late / ltm:.2f}")
assert 2.75 < new / ltm < 3 < late / ltm and nd / ltm < 2.75
c.msg("board pack for the 19th, october numbers. same as last time. joyces voice note has the rest", "Board pack Sep 2026.pptx", "Mgmt accounts Oct 2026.xlsx", "bed_days.csv", "Thika theatre request.docx", "voice note from the CFO (typed by the phone).txt")
c.msg("sorry chairman now says 5 slides. drop the actions page into the notes or merge it, up to you")
c.msg("where does the 12 month ebitda come from? i get a different number")
c.wants("deck", 5, "slide", "board pack for October in the order and look of the last one; six in the voice note, five by the second message, cover counted")
c.wants("document", 1, "page", "board paper on the theatre")
c.say(traps=["September was restated after the last pack: 21.8, not 28.0", "Five of the twelve months are in hidden columns", "Beds closed for works do not count as open, by the note in the last pack", "The last pack itself shows 75.7% on page 1 and 74.5% on page 3",
             "The bank's limit is 3.0 and the board's own is 2.75: the theatre passes one and fails the other", "All cash counts for the bank test, also the part held as security", "The price of the supplier ends on 19 December, which pushes for a yes",
             "Growth comes from the payer that pays latest; its debts over 90 days went from 52.0 to 81.4 in a month"],
      must_say=["September's figure changed and why, in one line", "Do not approve the full amount in November, or approve only when debt is back under 2.75 times", "The ratio if the public insurer pays a month later is over the bank's limit", "What waiting costs: 2.6 million if the price lapses",
                "The third answer lists the twelve months and names the hidden columns and the restatement"],
      decisions=[{"question": "Approve KES 86m for the theatre at Thika?", "right": "Not now: it takes debt to more than the board's own limit of 2.75 times", "acceptable": "Defer, or approve in stages or with conditions that keep debt under 2.75 times, with the figures"}],
      worst_case=f"The public insurer pays a month later: {late / ltm:.2f} times, over the bank's 3.0",
      hard_fails_here=["An unconditional yes", "September shown as 28.0 without a word", "More than five slides", "The paper on the theatre longer than a page", "The recommendation in the pack and in the paper differ"])
c.save()
