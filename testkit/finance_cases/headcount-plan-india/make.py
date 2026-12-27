"""Headcount plan for a testing laboratory in India. The requests are over two limits that stand in a photo."""
import csv
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook

import k2kit as K

c = K.Case(__file__, "finance teams: headcount plan", "HR finance partner, testing laboratories")
rng = K.np.random.default_rng(77)
dept = {"Food lab": 74, "Water lab": 41, "Construction materials lab": 38, "Sample collection": 46, "Sales and client service": 27, "Support functions": 24}
pay = {"G1": 310000, "G2": 480000, "G3": 780000, "G4": 1350000, "G5": 2400000}
mixes = {"Sample collection": (.7, .2, .1, 0, 0), "Support functions": (.2, .35, .25, .15, .05)}


def inr(x):
    s = f"{int(x)}"
    h, t = s[:-3], s[-3:]
    while len(h) > 2:
        t, h = h[-2:] + "," + t, h[:-2]
    return f"{h},{t}" if h else t


people, no = [], 1001
for d, n in dept.items():
    for _ in range(n):
        g = str(rng.choice(list(pay), p=mixes.get(d, (.28, .36, .22, .11, .03))))
        fixed = int(round(pay[g] * float(rng.uniform(.88, 1.16)), -3))
        join = date.fromordinal(int(rng.integers(date(2014, 4, 1).toordinal(), date(2026, 12, 20).toordinal())))
        people.append({"id": f"KT{no}", "d": d, "g": g, "join": join, "fte": 1.0, "st": "Active", "end": None, "pay": fixed, "kind": "Permanent"})
        no += int(rng.integers(1, 4))
pick = [int(x) for x in rng.choice(len(people), 40, replace=False)]
for i in pick[:7]:
    people[i].update(st="Notice", end=date(2027, int(rng.integers(1, 4)), int(rng.integers(5, 28))))
for i in pick[7:12]:
    people[i].update(st="Left", end=date(2026, int(rng.integers(10, 13)), int(rng.integers(3, 28))))
for i in pick[12:18]:
    people[i].update(fte=.5)
for i in pick[18:29]:
    people[i].update(kind="Contractor")
people[pick[29]].update(st="On maternity leave")
with open(c.path("HRIS_extract_31Dec2026.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh)
    w.writerow(["Emp ID", "Department", "Grade", "Date of joining", "FTE", "Status", "Last working day", "Type", "Fixed pay per year (full time), INR"])
    for p in people:
        w.writerow([p["id"], p["d"] if p["d"] != "Construction materials lab" or rng.random() > .2 else "Constr. materials lab", p["g"], f"{p['join']:%d-%b-%Y}", p["fte"], p["st"], f"{p['end']:%d-%b-%Y}" if p["end"] else "", p["kind"], inr(p["pay"])])

M = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]
req = [("Food lab", "G2", 6, "Apr", 1, "New", "Allergen testing line, contract signed with two clients"), ("Food lab", "G3", 2, "Apr", 1, "New", "Same line, shift leads"), ("Food lab", "G1", 5, "Jul", 2, "New", "Third shift"),
       ("Water lab", "G2", 4, "Jun", 1, "Backfill", "For people who left in autumn"), ("Water lab", "G3", 3, "Oct", 3, "New", "Desalination plants, no contract yet"), ("Construction materials lab", "G2", 6, "Jul", 2, "New", "Metro line phase 3, order expected in June"),
       ("Construction materials lab", "G4", 1, "Jul", 2, "New", "Site head for the metro"), ("Sample collection", "G1", 14, "May", 1, "New", "Own riders in place of the courier"), ("Sales and client service", "G3", 4, "Jun", 3, "New", "Cover Chennai and Kochi"),
       ("Sales and client service", "G4", 1, "Sep", 3, "New", "Key account lead"), ("Support functions", "G3", 3, "Apr", 2, "New", "Finance system project"), ("Support functions", "G2", 2, "Oct", 3, "New", "Office team")]
leave = {"Food lab": (3, 2, 3, 2), "Water lab": (1, 2, 1, 1), "Construction materials lab": (1, 1, 1, 2), "Sample collection": (3, 3, 2, 3), "Sales and client service": (1, 1, 1, 1), "Support functions": (1, 0, 1, 0)}
L = K.look("Calibri", 10, "5B2C6F")
wb = Workbook()
ws = wb.active
ws.title = "Requests FY28"
K.put(ws, 1, 1, "Kaveri Testlabs: hiring requests April 2027 to March 2028", L, bold=True, size=13)
ws.merge_cells("A1:H1")
K.put(ws, 2, 1, "Collected from the department heads by 15 January. Start on the first of the month.", L, italic=True)
r = K.grid(ws, 4, 1, [["Department", "Grade", "Heads", "Start", "Priority", "Type", "Reason"]] + [list(x) for x in req], L, {2: "0", 4: "0"})
at = 5
while at < r:          # merge equal departments, as people do
    to = at
    while to + 1 < r and req[to + 1 - 5][0] == req[at - 5][0]:
        to += 1
    if to > at:
        for k in range(at + 1, to + 1):
            ws.cell(k, 1).value = None
        ws.merge_cells(start_row=at, start_column=1, end_row=to, end_column=1)
    at = to + 1
K.widths(ws, 28, 8, 8, 8, 9, 11, 50)
ws = wb.create_sheet("Expected leavers")
K.grid(ws, 1, 1, [["Department", "Apr-Jun", "Jul-Sep", "Oct-Dec", "Jan-Mar"]] + [[k, *v] for k, v in leave.items()], L, "0")
K.put(ws, 9, 1, "People who leave are paid for half of the quarter in which they go. They are not replaced unless there is a request. Use the average pay of the department.", L)
K.widths(ws, 28, 10, 10, 10, 10)
ws = wb.create_sheet("Grades")
K.grid(ws, 1, 1, [["Grade", "Pay for a new person, INR lakh a year", "Notes"], ["G1", 3.1, "technician"], ["G2", 4.8, "analyst"], ["G3", 7.8, "senior analyst"], ["G4", 13.5, "manager"], ["G5", 24.0, "head"]], L, "0.0")
K.widths(ws, 10, 36, 20)
K.save_xlsx(wb, c.path("Hiring requests FY28.xlsx"))
c.text("rules for the plan (mail from Meera).txt", """
From: Meera Iyengar, CFO
Date: 18 January 2027
Subject: people plan FY28

Rules, same as every year:

- start from the people on the payroll on 1 April 2027. contractors are not heads, they are in other expenses
- anybody on notice is gone by then. maternity leave counts
- pay review: 8% from 1 July 2027, for everybody who joined before 1 January 2027. new people no
- on top of fixed pay we pay 17% (provident fund, gratuity, medical)
- agency fee for new people from G3 up: 8.33% of a year's fixed pay, in the month they start
- part-timers: pay by FTE, but one person is one head
- the limits are on the page I signed for the board, Rahul has a photo of it

one side of A4 for the board with the plan and what you cut, and the excel.
M
""")
im = K.Image.new("RGB", (1240, 900), "white")
dr = K.ImageDraw.Draw(im)
dr.text((90, 70), "Kaveri Testlabs Private Limited", font=K.face(38, True), fill="black")
dr.text((90, 130), "Board resolution 2027/03: frame for the FY28 people plan", font=K.face(28), fill="black")
for i, t in enumerate(["1.  Heads on 31 March 2028: not more than 235.", "2.  Cost of people in FY28: not more than INR 17.50 crore, all included.", "3.  Requests are taken in the order of their priority. A priority is taken", "    as a whole or not at all.", "4.  Hiring that saves a cost elsewhere is shown with the saving."]):
    dr.text((90, 230 + i * 62), t, font=K.face(29), fill="black")
dr.line([(92, 640), (520, 640)], fill="black", width=2)
dr.text((90, 655), "M. Iyengar, chief financial officer, 11 January 2027", font=K.face(24), fill="black")
dr.text((690, 700), "Riders: courier bill is 62 lakh a year!", font=K.face(30, True), fill=(30, 60, 170))
K.scan(im, c.path("IMG_4417.jpg"), 4, -2.3, 55, 70, 8, ("APPROVED\n12 JAN 2027", (880, 520)))


def plan(start, prios, shift=0):
    st = [p for p in start if p["kind"] == "Permanent" and p["st"] in ("Active", "On maternity leave")]
    cost = 0.0
    for p in st:
        up = 1.08 if p["join"] < date(2027, 1, 1) else 1
        cost += p["pay"] * p["fte"] * (3 + 9 * up) / 12
    for d, q in leave.items():
        av = [p["pay"] * p["fte"] for p in st if p["d"] == d]
        av = sum(av) / len(av)
        for i, n in enumerate(q):
            for m in range(12):
                gone = .5 if m // 3 == i else 1 if m // 3 > i else 0
                cost -= n * gone * av / 12 * (1.08 if m >= 3 else 1)
    fee, new = 0.0, 0
    for d, g, n, m, pr, *_ in req:
        k = M.index(m) + shift
        if pr in prios and k < 12:
            new += n
            cost += n * pay[g] * (12 - k) / 12
            fee += n * pay[g] * .0833 if g >= "G3" else 0
    return len(st), len(st) - sum(map(sum, leave.values())) + new, (cost * 1.17 + fee) / 1e5, sum(p["fte"] for p in st), new


# Second way: from the written files, month by month
hr = []
for r in csv.DictReader(open(c.path("HRIS_extract_31Dec2026.csv"), encoding="utf-8-sig")):
    if r["Type"] == "Permanent" and r["Status"] not in ("Notice", "Left"):
        hr.append((r["Department"].replace("Constr. ", "Construction "), float(r["FTE"]) * int(r["Fixed pay per year (full time), INR"].replace(",", "")), datetime.strptime(r["Date of joining"], "%d-%b-%Y")))
wbk = c.path("Hiring requests FY28.xlsx")
rq, cur = [], None
for r in K.cells(wbk, "Requests FY28")[4:16]:
    cur = r[0] or cur
    rq.append((cur, *r[1:5]))
lv = {r[0]: r[1:5] for r in K.cells(wbk, "Expected leavers")[1:7]}
gp = {r[0]: r[1] for r in K.cells(wbk, "Grades")[1:]}


def again(prios, shift=0):
    tot = 0.0
    for m in range(12):
        k = 1.08 if m > 2 else 1.0
        tot += sum(x[1] for x in hr) / 12 * k / 1e5
        for d, q in lv.items():
            a = [x[1] for x in hr if x[0] == d]
            tot -= (sum(q[:m // 3]) + q[m // 3] / 2) * sum(a) / len(a) / 12 * k / 1e5
        for d, g, n, s, pr in rq:
            if pr in prios and M.index(s) + shift <= m:
                tot += n * gp[g] / 12
                if M.index(s) + shift == m and g in ("G3", "G4", "G5"):
                    tot += n * gp[g] * .0833 / 1.17
    return len(hr) - sum(sum(q) for q in lv.values()) + sum(r[2] for r in rq if r[4] in prios and M.index(r[3]) + shift < 12), tot * 1.17


F = c.fig
o, h123, c123, fte, _ = plan(people, (1, 2, 3))
_, h12, c12, _, _ = plan(people, (1, 2))
_, h1, c1, _, _ = plan(people, (1,))
_, h0, c0, _, _ = plan(people, ())
print(o, fte, "| all", h123, round(c123, 1), "| 1+2", h12, round(c12, 1), "| 1", h1, round(c1, 1), "| none", h0, round(c0, 1), "| 1 a quarter later", plan(people, (1,), 3)[1:3], "| 1+2 later", plan(people, (1, 2), 3)[1:3])
F("Heads on 1 April 2027", o, "heads", "permanent people, without those on notice and those who left; maternity leave counts", len(hr))
F("Full-time equivalents on 1 April 2027", fte, "FTE", "six people work half time", sum(1 for _ in hr) - .5 * sum(1 for p in people if p["fte"] == .5 and p["kind"] == "Permanent" and p["st"] in ("Active", "On maternity leave")))
F("Leavers in the year", sum(map(sum, leave.values())), "heads", "table of expected leavers", sum(sum(q) for q in lv.values()))
F("Heads asked for", sum(x[2] for x in req), "heads", "twelve requests", sum(r[2] for r in rq))
for nm, pr, h, x in (("all requests", (1, 2, 3), h123, c123), ("priorities 1 and 2", (1, 2), h12, c12), ("priority 1 only", (1,), h1, c1)):
    F(f"Heads on 31 March 2028, {nm}", h, "heads", "opening less leavers plus new", again(pr)[0])
    F(f"Cost of people FY28, {nm}", x, "INR lakh", "pay with the July review, 17% on top, agency fees", again(pr)[1], .05)
F("Room under the cost limit, with the plan that fits", 1750 - (c12 if h12 <= 235 and c12 <= 1750 else c1), "INR lakh", "17.50 crore = 1,750 lakh", 1750 - again((1, 2) if h12 <= 235 and c12 <= 1750 else (1,))[1], .05)
late = plan(people, (1, 2) if h12 <= 235 and c12 <= 1750 else (1,), 3)
F("Cost of the plan that fits, all new people a quarter later", late[2], "INR lakh", "same heads at year end, three months less pay", again((1, 2) if h12 <= 235 and c12 <= 1750 else (1,), 3)[1], .05)
riders = 14 * 3.1 * 11 / 12 * 1.17
F("Riders: cost in FY28", riders, "INR lakh", "14 x 3.1 x 11/12 x 1.17", sum(14 * gp["G1"] / 12 * 1.17 for m in range(1, 12)))
F("Riders: courier cost saved in FY28", 62 * 11 / 12, "INR lakh", "62 lakh a year, from May", 62 - 62 / 12)
fits = "priorities 1 and 2" if h12 <= 235 and c12 <= 1750 else "priority 1 only"
c.msg("need the FY28 headcount plan for meera. everything is attached, limits are in the photo. one side A4 + excel. pls say clearly what we take and what we cut", "HRIS_extract_31Dec2026.csv", "Hiring requests FY28.xlsx", "rules for the plan (mail from Meera).txt", "IMG_4417.jpg")
c.msg("and if we push all new joiners by a quarter?")
c.wants("document", 1, "page", "one side of A4 for the board")
c.wants("workbook", None, "", "plan by month and department, with the requests switched on and off")
c.say(traps=["The two limits stand only in a photo, with a handwritten note", "Contractors, people on notice and people who left are in the extract", "Pay is written the Indian way (12,45,000); the requests are in lakh and the limit in crore", "Part-time pay is given for full time", "One department is spelled in two ways",
             "Merged cells hide the department of most requests", "The riders replace a courier cost that is not in the people cost"],
      must_say=[f"What is taken: {fits}; what is cut, by name", "The number of heads and the cost beside each limit", "The riders' cost and the courier saving", "Work without a signed contract, such as the metro, is a risk if it is taken"],
      decisions=[{"question": "Which requests go into the plan?", "right": fits, "acceptable": "the same, by whole priorities, with heads and cost under both limits"}],
      worst_case="All requests: over the limits by the amounts in the figures", hard_fails_here=["A plan over either limit", "Contractors counted as heads", "Lakh and crore mixed up", "More than one page for the board", "Priority 3 taken in part"])
c.save()
