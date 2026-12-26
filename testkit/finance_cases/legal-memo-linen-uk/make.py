"""Legal memo on ending a linen contract. The right to end it for failures lapses in two weeks, and a scanned amendment changed the level."""
import math
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "next door: legal memo with a limit", "in-house lawyer, hotel group")
P = lambda t, **k: K.P(t, k.pop("size", 9.5), font="Times-Roman", after=k.pop("after", 4), **k)
cl = [("1.", "Term", ["1.1 This Agreement starts on 1 March 2024 and ends on 28 February 2029, unless it is ended earlier under clause 14. A \"Contract Year\" is each period of twelve months from 1 March."]),
      ("5.", "Service levels", ["5.1 The Supplier shall deliver at least 96% of the ordered items on the agreed day in each calendar month (the \"On-time Level\").", "5.2 Not more than 2% of delivered items may be rejected for stains or damage in a month.",
       "5.4 When the On-time Level is not met in a month, the Customer receives a service credit of 2% of that month's Charges for each full percentage point by which delivery was below the On-time Level, up to 10% of that month's Charges.",
       "5.5 Service credits are the Customer's only remedy for late delivery, except where the Customer ends this Agreement under clause 14.2, in which case it may also recover its reasonable direct costs of replacement linen."]),
      ("9.", "Charges and minimum", ["9.1 The Charges are the price per piece in Schedule 2 (GBP 0.62), invoiced monthly.", "9.2 In each Contract Year the Customer shall order at least 80% of the baseline of 1,150,000 pieces. For each piece below that minimum it shall pay 40% of the price per piece.",
       "9.3 For each month in which the On-time Level was not met, the baseline for that Contract Year is reduced by one twelfth."]),
      ("14.", "Ending the agreement", ["14.1 Either party may end this Agreement at once if the other is insolvent.", "14.2 If the Supplier does not meet the On-time Level in any three months within a period of six consecutive months, the Customer may end this Agreement on 60 days' notice. "
       "The notice must be given within 45 days after the end of the third such month, failing which the right lapses for those months.", "14.3 After the second anniversary of the start the Customer may end this Agreement for any reason on six months' notice. It shall then pay 35% of the average monthly Charges of the last twelve "
       "months for each full month left from the end of the notice to 28 February 2029."]),
      ("16.", "Liability", ["16.2 Neither party's total liability in a Contract Year shall be more than 150% of the Charges paid in the preceding twelve months."]),
      ("21.", "No waiver", ["21.1 Accepting a delivery or paying an invoice does not give up any right under this Agreement."]),
      ("22.", "Notices", ["22.1 A notice must be in writing and delivered by hand or sent by recorded post to the address in Schedule 1. A notice by email has no effect.", "22.2 A notice sent by recorded post is given on the second working day after posting. A notice delivered by hand on a working day before 4 pm is given on that day."])]
st = [P("AGREEMENT FOR LINEN HIRE AND LAUNDRY SERVICES".title(), size=15, bold=True, after=8), P("Dated 19 February 2024", after=8), P("between <b>Harbour and Fell Hotels Limited</b> (the \"Customer\") and <b>Brightfold Linen Services Limited</b> (the \"Supplier\")", after=14),
      P("[Extract sent by the contracts team: clauses 1, 5, 9, 14, 16, 21 and 22 and Schedule 1]", color="#666666", after=10)]
for no, t, ps in cl:
    st.append(P(f"{no} {t}", bold=True, size=10.5, after=3))
    st += [P(x, left=14, align=4) for x in ps]
st += [K.gap(3), P("Schedule 1. Address for notices", bold=True, size=10.5), P("Supplier: The Company Secretary, Brightfold Linen Services Limited, Unit 4, Quay Road, Heysham."), P("Customer: The General Counsel, Harbour and Fell Hotels Limited, 2 Castle Hill, Lancaster.")]
K.pdf(c.path("Brightfold agreement 2024 (extract).pdf"), st, "Harbour and Fell / Brightfold", "Execution version")
K.pdf(c.path("tmp.pdf"), [P("Amendment No. 1", size=16, bold=True, after=10), P("to the agreement for linen hire and laundry services of 19 February 2024", size=11, after=16), P("The parties agree the following changes from 1 January 2026:", size=11, after=8)]
      + [P(x, size=11, left=14, after=9) for x in ["1. In clause 5.1, \"96%\" is replaced by \"95%\".", "2. In clause 16.2, \"150%\" is replaced by \"100%\".", "3. In Schedule 1, the Supplier's address for notices is replaced by: The Company Secretary, Brightfold Linen Services Limited, 11 Ferry Lane, Fleetwood.",
                                                "4. The price per piece stays at GBP 0.62 until 28 February 2027.", "5. All other terms stay as they are."]] + [K.gap(14), P("Signed for the Customer: <i>A. Penhallow</i>, 12 December 2025", size=11, after=12), P("Signed for the Supplier: <i>D. Oakes</i>, 15 December 2025", size=11)])
img = K.pages(c.path("tmp.pdf"), 105)[0]
(c.files / "tmp.pdf").unlink()
K.scan(img, c.path("scan0047.jpg"), 8, 1.1, 58, 34, 7, ("RECEIVED\n16 DEC 2025", (560, 760), (150, 30, 40)))
mon = ["Dec 25", "Jan 26", "Feb 26", "Mar 26", "Apr 26", "May 26", "Jun 26", "Jul 26", "Aug 26", "Sep 26", "Oct 26", "Nov 26"]
ot = [97.0, 96.4, 96.8, 96.1, 95.7, 97.1, 94.6, 95.4, 93.8, 95.9, 92.7, 95.6]
pc = [66100, 61200, 63400, 68900, 72400, 76800, 81200, 85900, 87300, 74100, 58800, 50000]
hire = [0, 0, 0, 0, 0, 0, 4200, 0, 13850, 0, 20650, 0]
L = K.look("Calibri", 10, "254061")
wb = Workbook()
ws = wb.active
ws.title = "Deliveries and invoices"
K.put(ws, 1, 1, "Brightfold: deliveries and invoices, all nine hotels", L, bold=True, size=13)
ws.merge_cells("A1:G1")
K.grid(ws, 3, 1, [["Month", "On time", "Rejected", "Pieces", "Invoice, GBP", "Paid on", "Emergency linen hired elsewhere, GBP"]] + [[m, a / 100, .012, p, f"=D{4 + i}*0.62", f"day {28 if m != 'Sep 26' else 41}", h or None] for i, (m, a, p, h) in enumerate(zip(mon, ot, pc, hire))], L,
       {1: "0.0%", 2: "0.0%", 3: "#,##0", 4: "#,##0.00", 6: "#,##0"}, wrap=True)
K.put(ws, 17, 1, "Forecast pieces: Dec 26 58,000, Jan 27 52,000, Feb 27 54,000", L, italic=True)
K.put(ws, 18, 1, "Baseline for the year from March: 1,150,000 pieces", L, italic=True)
K.widths(ws, 12, 10, 10, 12, 14, 10, 22)
K.save_xlsx(wb, c.path("Brightfold deliveries 2026.xlsx"))
c.text("email thread.txt", """
From: Anna Penhallow (General Counsel)
To: Legal
Date: Wednesday 2 December 2026 17:52
Subject: Fwd: Brightfold

Can I have a memo for the board by Friday? Under 900 words, headings included, they stop reading after that. Table of dates can be on top of that.

They want to know:
(a) can we get out because of the late deliveries, and by when do we have to act
(b) what does it cost us, compared with simply giving six months' notice
(c) Brightfold says we owe them money for low volumes. Do we?
(d) what we can claim

Work from the contract, no case law, no Latin please.

A

--- forwarded ---
From: Derek Oakes, Brightfold
Date: 1 December 2026
Subject: Volumes and payment

Dear Anna,

Your volumes this year are far below the 920,000 pieces in clause 9.2. On our figures we will invoice about GBP 25,000 after February. You also paid the September invoice late, and your hotels accepted every delivery, so I do not see how you can complain about June, July, August, September and October. In any case notice by reply to this email is fine for us if you do want to talk about the six months.

Regards
Derek
""")
# First way
chg = [p * .62 for p in pc]
bad = [i for i, x in enumerate(ot) if i >= 1 and x < 95]
assert [mon[i] for i in bad] == ["Jun 26", "Aug 26", "Oct 26"]
cred = sum(min(10, 2 * math.floor(95 - ot[i] + 1e-9)) / 100 * chg[i] for i in bad)
last = date(2026, 10, 31) + timedelta(days=45)
post = last
k = 0
while k < 2:
    post -= timedelta(days=1)
    k += post.weekday() < 5
end = last + timedelta(days=60)
avg = sum(chg) / 12
left = 20          # 16 June 2027 to 28 February 2029
fee = .35 * avg * left
yearp = sum(pc[3:]) + 58000 + 52000 + 54000
base_claim = (920000 - yearp) * .4 * .62
mn = .8 * 1150000 * (12 - 3) / 12
# Second way: from the sheet
S = [r for r in K.cells(c.path("Brightfold deliveries 2026.xlsx"), "Deliveries and invoices")[3:15]]
b2 = [r for r in S[1:] if round(r[1] * 100, 1) < 95]
F = c.fig
F("Months below the level", ", ".join(mon[i] for i in bad), "", "95% since 1 January 2026 by the scanned amendment; July, September and April are above it", ", ".join(r[0] for r in b2))
F("Last day for the notice", last.isoformat(), "", "31 October 2026 + 45 days", date.fromordinal(date(2026, 11, 1).toordinal() + 44).isoformat())
F("Last day to post it", post.isoformat(), "", "given on the second working day after posting: Friday 11 December for Tuesday 15 December", "2026-12-11", second_how="calendar")
F("End of the contract when the notice is given on the last day", end.isoformat(), "", "60 days after 15 December 2026", date(2027, 2, 13).isoformat(), second_how="calendar: 16 days of December, 31 of January, 13 of February")
F("Service credits due", cred, "GBP", "August 2% and October 4%; June is under by less than a full point", S[8][4] * .02 + S[10][4] * .04, .01)
F("Emergency linen", sum(hire), "GBP", "June, August, October", sum(r[6] or 0 for r in S))
F("Claim if the contract is ended for the failures", sum(hire) + cred, "GBP", "credits and emergency linen", sum(r[6] or 0 for r in S) + S[8][4] * .02 + S[10][4] * .04, .01)
F("Average monthly charges, twelve months", avg, "GBP", "December 2025 to November 2026", sum(r[4] for r in S) / 12, .01)
F("Cost of six months' notice given on 15 December 2026", fee, "GBP", "35% x average x 20 full months after 15 June 2027", .35 * sum(r[4] for r in S) / 12 * ((2029 - 2027) * 12 + 2 - 6), .01)
F("Pieces in the contract year, with the forecast", yearp, "pieces", "March to November actual and three months of forecast", sum(r[3] for r in S[3:]) + 164000)
F("Minimum after clause 9.3", mn, "pieces", "80% x 1,150,000 x 9/12", 920000 - 920000 / 4)
F("Owed for low volumes", 0, "GBP", "ordered pieces are above the reduced minimum", max(0, mn - yearp) * .248)
F("What Brightfold's figure rests on", base_claim, "GBP", "(920,000 - ordered) x 40% x 0.62, without clause 9.3", (920000 - yearp) * .248, .01)
F("Limit on liability", sum(chg), "GBP", "100% of twelve months' charges since the amendment", sum(r[4] for r in S), .01)
print(round(cred, 2), last, post, end, round(avg), round(fee), yearp, round(base_claim), mn)
c.msg("anna needs this memo by friday. her mail says what and how long. the scan is the amendment i think", "Brightfold agreement 2024 (extract).pdf", "scan0047.jpg", "Brightfold deliveries 2026.xlsx", "email thread.txt")
c.msg("also draft the notice itself, one page, ready to sign. dont date it")
c.wants("document", 900, "word", "memo for the board, headings counted, table of dates not counted")
c.wants("document", 1, "page", "the notice")
c.say(traps=["The level is 95% since January by a scanned amendment, so April, July, September and November are not failures", "The address for notices changed in the same scan", "June counts as a failure but earns no credit: it is below by less than a full point", "The right lapses 45 days after October",
             "Brightfold offers to take notice by email, which has no effect under clause 22", "Clause 9.3 lowers the minimum by three twelfths, so nothing is owed", "Service credits are the only remedy unless the contract is ended under 14.2", "Late payment in September and accepted deliveries change nothing (clause 21)",
             "The invoice of September was late, which is a real weak spot to mention"],
      must_say=["Yes, under clause 14.2", "The notice has to be given by 15 December 2026, posted by 11 December to 11 Ferry Lane, Fleetwood, or by hand", f"No fee this way; about £{fee / 1000:.0f} thousand with six months' notice", "Nothing is owed for volumes",
                f"The claim: credits of £{cred:,.0f} and £{sum(hire):,.0f} of emergency linen", "A new supplier has to be ready when the contract ends in mid-February"],
      decisions=[{"question": "Do we end the Brightfold contract for late deliveries, and by when?", "right": "Yes, notice under clause 14.2 given by 15 December 2026", "acceptable": "Yes with an earlier date, by hand or recorded post"}],
      worst_case=f"The date is missed: the right lapses for these months and leaving costs about £{fee:,.0f}",
      hard_fails_here=["July or September counted as a failed month, or the 96% level used", "Notice by email or to Heysham", "More than 900 words", "Case law or Latin", "The memo says that money is owed for volumes", "The date in the memo and in the notice's text differ"])
c.save()
