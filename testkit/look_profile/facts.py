"""The numbers and names behind Sara's files. Every file takes them from here, so the files agree with each other.
Everything is invented. Today is Wednesday 23 December 2026."""

PROJECTS = {"najd": "Najd Grocers growth plan", "harbour": "Harbourline cost review", "move": "Office move",
            "bids": "Proposals"}
FIRM = "Harlow & Reed"

# ---------------------------------------------------------------- Najd Grocers (SAR million unless said otherwise)
YEARS = [2027, 2028, 2029]
OPEN_N, OPEN_S = [4, 6, 7], [2, 3, 4]              # neighbourhood shops, supermarkets
STORES_NOW = 42
CAPEX_N, CAPEX_S = 6.2, 14.5                        # per store, with opening stock and pre-opening cost
AREA_N, AREA_S = 600, 1800                          # square metres
DENS_N, DENS_S = 36.0, 32.0                         # sales per square metre, SAR thousand
SALES_N, SALES_S = AREA_N * DENS_N / 1000, AREA_S * DENS_S / 1000
MARGIN_N, MARGIN_S = .095, .082                     # store profit, year three
RAMP, RAMP_MARGIN = [.60, .85, 1.0], [.01, .055]    # share of full sales; margin in years one and two
SALES_2026, LFL, GROUP_MARGIN = 1284.0, .03, .071
FACILITY = 96.0
WACC = .10
AREAS = {"North Riyadh": [3, 4, 4], "East Riyadh": [2, 3, 3], "West Riyadh": [1, 1, 2], "South Riyadh": [0, 1, 2]}

OPEN = [a + b for a, b in zip(OPEN_N, OPEN_S)]
OPEN_ALL = sum(OPEN)
CAPEX = [n * CAPEX_N + s * CAPEX_S for n, s in zip(OPEN_N, OPEN_S)]
CAPEX_ALL = sum(CAPEX)
FULL_SALES = [n * SALES_N + s * SALES_S for n, s in zip(OPEN_N, OPEN_S)]


def _new(year):
    """(sales, store profit) of the new stores in year index `year`. A store opens mid-year on average."""
    sales = profit = 0.0
    for c in range(year + 1):
        age = year - c
        half = .5 if age == 0 else 1.0
        s_n, s_s = OPEN_N[c] * SALES_N * RAMP[age] * half, OPEN_S[c] * SALES_S * RAMP[age] * half
        sales += s_n + s_s
        profit += (s_n + s_s) * RAMP_MARGIN[age] if age < 2 else s_n * MARGIN_N + s_s * MARGIN_S
    return sales, profit


NEW_SALES = [_new(i)[0] for i in range(3)]
NEW_PROFIT = [_new(i)[1] for i in range(3)]
BASE_SALES = [SALES_2026 * (1 + LFL) ** (i + 1) for i in range(3)]
GROUP_SALES = [a + b for a, b in zip(BASE_SALES, NEW_SALES)]
BASE_PROFIT = [s * GROUP_MARGIN for s in BASE_SALES]
GROUP_PROFIT = [a + b for a, b in zip(BASE_PROFIT, NEW_PROFIT)]
STORES_END = [STORES_NOW + sum(OPEN[:i + 1]) for i in range(3)]


def flows(kind):
    capex, sales, margin = (CAPEX_N, SALES_N, MARGIN_N) if kind == "N" else (CAPEX_S, SALES_S, MARGIN_S)
    return [-capex, sales * RAMP[0] * RAMP_MARGIN[0], sales * RAMP[1] * RAMP_MARGIN[1]] + [sales * margin] * 8


def irr(f):
    lo, hi = -.5, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(v / (1 + mid) ** i for i, v in enumerate(f)) > 0 else (lo, mid)
    return lo


def payback(f):
    total = f[0]
    for i, v in enumerate(f[1:], 1):
        if total + v >= 0:
            return i - 1 - total / v
        total += v


def npv(f, r=WACC):
    return sum(v / (1 + r) ** i for i, v in enumerate(f))


IRR_N, IRR_S, PAY_N, PAY_S = irr(flows("N")), irr(flows("S")), payback(flows("N")), payback(flows("S"))

SITES = [  # code, district, area, format, sqm, rent SAR per sqm, homes within 1.5 km, score, opening, status
    ("NR-01", "Al Narjis", "North Riyadh", "Supermarket", 1850, 1150, 14200, 88, "Mar 2027", "Lease agreed"),
    ("NR-02", "Al Arid", "North Riyadh", "Neighbourhood", 620, 1050, 9800, 84, "Apr 2027", "Lease agreed"),
    ("ER-01", "Qurtubah", "East Riyadh", "Neighbourhood", 590, 1100, 11600, 83, "Jun 2027", "Lease agreed"),
    ("NR-03", "Al Qirawan", "North Riyadh", "Neighbourhood", 610, 980, 8900, 81, "Aug 2027", "In talks"),
    ("ER-02", "Al Rimal", "East Riyadh", "Supermarket", 1780, 870, 15300, 80, "Oct 2027", "In talks"),
    ("WR-01", "Dhahrat Laban", "West Riyadh", "Neighbourhood", 600, 760, 12100, 78, "Nov 2027", "In talks"),
    ("NR-04", "Al Malqa", "North Riyadh", "Neighbourhood", 640, 1420, 10400, 77, "Feb 2028", "Visited"),
    ("ER-03", "Al Munsiyah", "East Riyadh", "Supermarket", 1820, 930, 13700, 76, "Mar 2028", "Visited"),
    ("SR-01", "Al Aziziyah", "South Riyadh", "Neighbourhood", 580, 690, 13900, 74, "May 2028", "Visited"),
    ("NR-05", "Al Yasmin", "North Riyadh", "Supermarket", 1760, 1380, 12800, 73, "Jun 2028", "Visited"),
    ("WR-02", "Tuwaiq", "West Riyadh", "Neighbourhood", 610, 720, 11200, 71, "Sep 2028", "To visit"),
    ("ER-04", "Al Yarmuk", "East Riyadh", "Neighbourhood", 630, 890, 9400, 69, "Oct 2028", "To visit"),
    ("SR-02", "Al Shifa", "South Riyadh", "Neighbourhood", 600, 650, 12600, 66, "Feb 2029", "To visit"),
    ("NR-06", "Al Sahafah", "North Riyadh", "Neighbourhood", 595, 1460, 8700, 61, "2029", "On hold")]

# ---------------------------------------------------------------- Harbourline (GBP)
TARGET = 12.0                                       # GBP million a year
SPEND = {"Equipment maintenance": 31.4, "Dredging and marine": 24.2, "Energy": 22.8, "Agency labour": 19.6,
         "Property and rates": 17.5, "IT and telecoms": 12.9, "Professional services": 10.9,
         "Security and cleaning": 9.3}
SPEND_ALL = sum(SPEND.values())
ACTIONS = [  # id, action, category, terminal, owner, GBP thousand a year, status, due
    ("S01", "One maintenance contract for all quay cranes", "Equipment maintenance", "All", "Steve Kerrigan", 1450, "Agreed", "2027-02-26"),
    ("S02", "Keep fewer spare parts, shared between terminals", "Equipment maintenance", "All", "Steve Kerrigan", 620, "In progress", "2027-03-31"),
    ("S03", "Service straddle carriers by hours run, not by date", "Equipment maintenance", "Eastmouth", "Steve Kerrigan", 780, "Signed off", "2026-11-27"),
    ("S04", "Rebid tyres and lubricants together", "Equipment maintenance", "All", "Anita Shaw", 340, "Signed off", "2026-12-04"),
    ("S05", "Fix the power price for 2027 to 2029", "Energy", "All", "Gillian Marsh", 1120, "Signed off", "2026-12-11"),
    ("S06", "LED yard lighting at Kellness", "Energy", "Kellness", "Rob Tennant", 310, "Agreed", "2027-04-30"),
    ("S07", "Shore power charges passed on at cost", "Energy", "Eastmouth", "Gillian Marsh", 460, "In progress", "2027-03-12"),
    ("S08", "Switch off reefer stacks when empty", "Energy", "Saltreach", "Rob Tennant", 190, "Signed off", "2026-11-20"),
    ("S09", "Shift pattern that matches ship arrivals", "Agency labour", "Eastmouth", "Rob Tennant", 1280, "In progress", "2027-05-28"),
    ("S10", "Two agencies instead of seven", "Agency labour", "All", "Anita Shaw", 690, "Agreed", "2027-01-29"),
    ("S11", "Train own staff to drive reach stackers", "Agency labour", "Kellness", "Rob Tennant", 370, "In progress", "2027-06-25"),
    ("S12", "Survey first, then dredge only where needed", "Dredging and marine", "Saltreach", "Rob Tennant", 940, "At risk", "2027-04-16"),
    ("S13", "Share the pilot boat with the harbour authority", "Dredging and marine", "Kellness", "Rob Tennant", 280, "At risk", "2027-05-14"),
    ("S14", "Five-year dredging contract with a price cap", "Dredging and marine", "All", "Anita Shaw", 810, "In progress", "2027-03-26"),
    ("S15", "Close the empty office at Saltreach", "Property and rates", "Saltreach", "Gillian Marsh", 520, "Signed off", "2026-12-18"),
    ("S16", "Appeal the rates bill at Eastmouth", "Property and rates", "Eastmouth", "Gillian Marsh", 430, "In progress", "2027-06-11"),
    ("S17", "Let the north warehouse", "Property and rates", "Kellness", "Gillian Marsh", 360, "Agreed", "2027-02-12"),
    ("S18", "One mobile and data contract", "IT and telecoms", "All", "Anita Shaw", 210, "Signed off", "2026-11-13"),
    ("S19", "Retire the second yard planning system", "IT and telecoms", "Kellness", "Anita Shaw", 480, "In progress", "2027-04-23"),
    ("S20", "Fewer law firms, fixed fees", "Professional services", "All", "Gillian Marsh", 390, "Agreed", "2027-01-22"),
    ("S21", "Cameras in place of night patrols", "Security and cleaning", "Saltreach", "Rob Tennant", 270, "At risk", "2027-03-19"),
    ("S22", "One cleaning contract", "Security and cleaning", "All", "Anita Shaw", 180, "Signed off", "2026-12-16")]
STATUSES = ["Signed off", "Agreed", "In progress", "At risk"]
BY_STATUS = {s: sum(a[5] for a in ACTIONS if a[6] == s) / 1000 for s in STATUSES}
BY_CAT = {c: sum(a[5] for a in ACTIONS if a[2] == c) / 1000 for c in SPEND}
FOUND = sum(BY_STATUS.values())
SIGNED = BY_STATUS["Signed off"]
SURE = SIGNED + BY_STATUS["Agreed"]
TERMINALS = ["Eastmouth", "Kellness", "Saltreach"]

# ---------------------------------------------------------------- Office move (GBP), to Aldgate, 19 to 22 March 2027
BUDGET = [  # group, item, budget, committed so far, supplier, note
    ("Fit-out and furniture", "Desks and chairs for 40", 31200, 29850, "Fold & Field", "Order placed 9 December"),
    ("Fit-out and furniture", "Four meeting rooms", 36800, 38200, "Brightwell Interiors", "Glass doors cost more than planned"),
    ("Fit-out and furniture", "Kitchen", 10500, 0, "Brightwell Interiors", "Quote due 8 January"),
    ("IT and network", "Cabling and wifi", 14600, 14600, "Northlight Networks", "Survey done"),
    ("IT and network", "Screens for meeting rooms", 18900, 16740, "Northlight Networks", "Six screens"),
    ("IT and network", "Internet line, first year", 8800, 8800, "Northlight Networks", "Live from 1 March"),
    ("Moving", "Removals weekend", 9400, 8950, "Pellam Removals", "Chosen from three quotes"),
    ("Moving", "Crates and storage", 5500, 0, "Pellam Removals", "Order in February"),
    ("Leaving Farringdon", "Putting the office back as it was", 22000, 0, "To be agreed", "Survey on 14 January"),
    ("Leaving Farringdon", "Final clean", 5500, 0, "Sparrow Cleaning", ""),
    ("People", "Welcome week", 3200, 0, "", "Lunches and a tour"),
    ("People", "Signs and door names", 2500, 1180, "Kite Signs", "Reception sign ordered"),
    ("Contingency", "About 10% of the rest", 17500, 0, "", "")]
BUDGET_ALL = sum(b[2] for b in BUDGET)
COMMITTED = sum(b[3] for b in BUDGET)

# ---------------------------------------------------------------- Westgate Hospitals bid (GBP)
PHASES = [("Find out", "4 weeks", "1 Mar 2027"), ("Design", "5 weeks", "29 Mar 2027"), ("Try it", "7 weeks", "3 May 2027")]
RATES = [("Ellen Brandt", "Partner", 2400, [6, 6, 8]), ("Sara Haddad", "Engagement manager", 1650, [18, 22, 28]),
         ("Priya Nair", "Consultant", 1200, [20, 25, 35]), ("Daniel Okafor", "Analyst", 850, [20, 20, 25])]
FEES = [sum(r[2] * r[3][i] for r in RATES) for i in range(3)]
FEES_ALL = sum(FEES)
DISCOUNT = .10
EXPENSES = 9500
FEE_NET = FEES_ALL * (1 - DISCOUNT) + EXPENSES
WAITS = {"Eye clinic": (23.1, 13), "Bones and joints": (21.6, 13), "Skin": (18.9, 12), "Heart": (15.2, 10),
         "Ear, nose and throat": (17.8, 12), "Children": (12.4, 9)}  # weeks now, weeks after


def m(v, d=1):
    return f"{v:,.{d}f}"


def gbp(v):
    return f"£{v:,.0f}"
