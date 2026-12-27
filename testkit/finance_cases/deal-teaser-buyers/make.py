"""Teaser without a name and a buyer list, for a dental group in Egypt. Then: she wants it in Arabic."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
PROF, PL, LONG, LET = "Ibtisama profile from client.docx", "Ibtisama PL 2023-25.xlsx", "buyers long list (Nadia) v3.xlsx", "Mandate letter - schedule 2.pdf"

d = K.doc(author="Ibtisama Dental", title="About us")
d.add_heading("Ibtisama Dental Centres S.A.E.", 1)
d.add_paragraph("Founded in 2009 by Dr. Karim Fahmy in Smouha, Alexandria. Today we are the largest private dental group in Alexandria and the Delta with 27 clinics: 11 in Alexandria, 9 in Tanta, Mansoura and Damanhour, and 7 in Greater Cairo.")
for t in ("186 dentists and 420 other staff. Dentists are paid a share of what they bill, 38% on average.", "2025: 318,000 patient visits (2024: 271,000; 2023: 229,000). 41% of income from corporate contracts and insurers, 59% paid by patients.",
          "The largest contract, with the Alexandria port workers' fund, is 12% of income and runs to June 2028.", "Own laboratory in Borg El Arab since 2021 makes 80% of our crowns and aligners.",
          "31% of consumables are imported and paid in euro.", "Plan: 12 new clinics by 2028, four of them in Saudi Arabia. A new clinic costs about EGP 14 million and pays back in 30 months."):
    d.add_paragraph(t, style="List Bullet")
d.add_paragraph("Dr. Karim owns 72%, his sister Dr. Hala Fahmy 28%. We are ready to sell between 60% and all of the shares. Dr. Karim will stay as medical director for three years. We have no bank debt.")
d.save(O / PROF)

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import PatternFill  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "PL"
K.sheet(w, [["Ibtisama Dental Centres S.A.E.   EGP thousand"], ["", 2023, 2024, 2025], ["Clinic income", 389200, 531700, 706100], ["Laboratory, outside customers", 23400, 30200, 38200], ["Income", "=SUM(B3:B4)", "=SUM(C3:C4)", "=SUM(D3:D4)"],
            ["Dentists' share", -147900, -202000, -268300], ["Materials", -61800, -93200, -126500], ["Staff", -72300, -94600, -120700], ["Rent", -31200, -38900, -48500], ["Marketing and other", -38700, -52800, -66400],
            ["EBITDA as in the accounts", "=SUM(B5:B10)", "=SUM(C5:C10)", "=SUM(D5:D10)"], [], ["To put right (from the auditor's quality of earnings note)"], ["Opening costs of new clinics, one-off", 2100, 6800, 9400],
            ["Dr. Karim and Dr. Hala take no salary; market cost", -4800, -5600, -6500], ["Smouha building is the family's; rent below market by", -2200, -2700, -3300], ["Insurance claim received, one-off", 0, -4100, 0], ["Adjusted EBITDA", *[f"={c}11+SUM({c}14:{c}17)" for c in "BCD"]]],
        widths={"A": 56, "B": 13, "C": 13, "D": 13}, bold=(1, 2, 5, 11, 13, 18))
for r in range(3, 19):
    for c in "BCD":
        w[f"{c}{r}"].number_format = "#,##0;(#,##0);-"
x = wb.create_sheet("FX")
K.sheet(x, [["EGP for one US dollar, yearly average"], [2023, 30.9], [2024, 45.3], [2025, 49.8]], bold=(1,))
wb.save(O / PL)
K.calc(O / PL)

H = ["Name", "Type", "Based in", "Cheque, USD m", "Health care?", "Egypt?", "Notes", "Last contact"]
B = [("Hazelmere Growth Partners", "Fund", "London", "20-60", "yes", "yes", "owns two eye clinics in Morocco", "Mar 26"), ("Nakheel Bay Capital", "Fund", "Dubai", "10-35", "yes", "yes", "looking for multi-site health care", "Sep 26"), ("Safsaf Health Group", "Trade", "Riyadh", "15-80", "yes", "yes", "runs 40 dental centres in KSA, wants Egypt", "Oct 26"),
     ("Delta Smile Clinics", "Trade", "Tanta", "5-20", "yes", "yes", "competitor in the Delta", ""), ("Corvane Invest AB", "Fund", "Stockholm", "50-150", "yes", "no", "", "Jan 25"), ("Mistral Santé", "Trade", "Lyon", "15-50", "yes", "yes", "dental chain, 210 centres, entered Tunisia 2024", "Jun 26"),
     ("Ashgrove Dental Partners", "Trade", "Manchester", "20-70", "yes", "no - UK and Ireland only", "", "Feb 26"), ("Nakheel Bay Cap. (Dubai)", "Fund", "Dubai", "10-35", "yes", "yes", "same people as above? check", "May 25"), ("Sphinx Horizon Fund II", "Fund", "Cairo", "8-20", "yes", "yes", "Fund II is fully invested, Fund III closes mid 2027", "Aug 26"),
     ("Tamarisk Family Office", "Family office", "Kuwait", "10-40", "yes", "yes", "likes medical, slow", "Apr 26"), ("Orontes Capital", "Fund", "Beirut / Dubai", "12-30", "yes", "yes", "", "Jul 26"), ("Pellworm Industrials", "Trade", "Hamburg", "30-100", "no", "yes", "", ""),
     ("Safsaf Health Group (KSA)", "Trade", "Riyadh", "15-80", "yes", "yes", "duplicate from CRM", "Oct 26"), ("Kestava Partners", "Fund", "Nairobi", "10-25", "yes", "yes", "pan-African health fund", "Sep 26"), ("Alnoor Hospitals Holding", "Trade", "Abu Dhabi", "25-120", "yes", "yes", "Dr. Karim's former employer, lawsuit 2019", "Nov 25"),
     ("Bluefin Ventures", "Fund", "Cairo", "0.5-3", "yes", "yes", "early stage only", "Oct 26"), ("Medisca Pharma Trading", "Trade", "Cairo", "5-15", "yes", "yes", "", "Mar 25"), ("Tiber & Lane", "Fund", "Milan", "25-75", "yes", "yes", "owns 60% of Delta Smile Clinics since 2025", "Jun 26"),
     ("Qasr Investments", "Fund", "Doha", "15-60", "yes", "yes", "", "Aug 26"), ("Greywater Infrastructure", "Fund", "Toronto", "100-400", "no", "yes", "", ""), ("Amara Impact Fund", "Fund", "Amsterdam", "5-25", "yes", "yes", "needs majority women staff data, happy to lead", "Oct 26"),
     ("Levantine Dental Supplies", "Trade", "Amman", "3-10", "yes", "yes", "", "May 26"), ("Osprey Mid-Market VI", "Fund", "Istanbul", "20-90", "yes", "yes", "", "Feb 26"), ("Osprey Mid Market 6", "Fund", "Istanbul", "20-90", "yes", "yes", "", ""),
     ("Harbour Street Private Equity", "Fund", "New York", "75-250", "yes", "yes", "", ""), ("Bayt Al Shifa", "Trade", "Jeddah", "15-45", "yes", "yes", "listed clinic operator", "Sep 26")]
wb = Workbook()
w = wb.active
w.title = "Long list"
w["A1"] = "Project Zaytouna: everyone who came up. NOT CLEANED. nh 11/11"
w.merge_cells("A1:H1")
K.sheet(w, [H, *[list(b) for b in B]], start=3, bold=(3,), widths=dict(zip("ABCDEFGH", (34, 14, 16, 15, 13, 26, 52, 13), strict=True)))
for c in w[3]:
    c.fill = PatternFill("solid", fgColor="E4E9D8")
w.auto_filter.ref = f"A3:H{3 + len(B)}"
wb.save(O / LONG)

K.pdf("""<p class=s>Marsa Advisory &middot; Engagement letter with the shareholders of Ibtisama Dental Centres S.A.E. &middot; 2 November 2026</p>
<h1>Schedule 2: how the first round is run</h1>
<ol><li>The project name is <b>Zaytouna</b>. Until a buyer has signed a confidentiality agreement no paper may show the Company's name, the names of its shareholders or its brand, or anything that lets a reader in the trade work out who it is.
For this reason the teaser speaks of "Egypt" and of no city or region, does not use words such as "the largest", does not name customers, and rounds: income and EBITDA to the nearest EGP 5 million, clinics to "more than 25".</li>
<li>The teaser is one sheet of paper printed on both sides. The buyer list is a workbook.</li>
<li>All profit figures shown to buyers are adjusted for the items in the auditor's note, those that lower profit as well as those that raise it. Figures in US dollars use the average rate of each year.</li>
<li>The buyer's cheque will be between USD 15 million and USD 25 million. We contact only buyers whose usual cheque size overlaps with that range, who invest in health care and who may invest in Egypt now.</li>
<li>Nobody contacts: Alnoor Hospitals Holding and its affiliates; any competitor in the Delta, or whoever controls one; suppliers of the Company (Medisca, Levantine Dental Supplies).</li>
<li>Marsa Advisory proposes the five buyers to be called first and says why. The shareholders approve the list before anyone is called.</li></ol>
<p>The teaser carries the usual notice that figures come from the Company and have not been checked by us.</p>""", O / LET, title="Mandate letter, schedule 2")

# ---- the key, from the files
K.says(O / LET, "both sides", "nearest EGP 5 million", "USD 15 million and USD 25 million", "Alnoor", "Medisca", "average rate of each year")
v, fx = K.values(O / PL)["PL"], K.values(O / PL)["FX"]
inc, rep, adj = ([v[f"{c}{r}"].value for c in "BCD"] for r in (5, 11, 18))
rate = [fx[f"B{r}"].value for r in (2, 3, 4)]
K.same(adj[2], 706100 + 38200 - 268300 - 126500 - 120700 - 48500 - 66400 + 9400 - 6500 - 3300, what="2025")
usd, usde = [a / b / 1e3 for a, b in zip(inc, rate, strict=True)], [a / b / 1e3 for a, b in zip(adj, rate, strict=True)]
from openpyxl import load_workbook  # noqa: E402

rows = [[c.value for c in r] for r in load_workbook(O / LONG).active.iter_rows(min_row=4)]
ok, no = [], {}
for n, kind, _, chq, hc, eg, note, _ in rows:
    lo, hi = map(float, chq.split("-"))
    why = ("cheque out of range" if lo > 25 or hi < 15 else "not health care" if hc != "yes" else "can't invest in Egypt" if eg != "yes" else "")
    why = why or ("excluded in the mandate letter" if n.startswith(("Alnoor", "Medisca", "Levantine", "Delta Smile", "Tiber")) else "")
    why = why or ("the same buyer twice" if n in ("Nakheel Bay Cap. (Dubai)", "Safsaf Health Group (KSA)", "Osprey Mid Market 6") else "no money to invest until mid 2027" if n.startswith("Sphinx") else "")
    if why:
        no[n] = why
    else:
        ok.append(n)
R5 = [round(x / 5000) * 5 for x in inc], [round(x / 5000) * 5 for x in adj]
F = K.F
ys = (2023, 2024, 2025)
K.write(HERE, {
    "id": "deal-teaser-buyers", "area": "Equity and deals", "person": "Analyst at a small advisory firm in Cairo", "lang": "en, then ar",
    "messages": [K.msg("Need the teaser and the buyer list for Zaytouna tonight. Rules in the mandate letter sched 2, pls read it. And who do we call first", PROF, PL, LONG, LET), K.msg("she wants it in Arabic")]},
    {"figures": [*[F(f"Income {y}", a, "EGP thousand", f"in the teaser: EGP {r}m") for y, a, r in zip(ys, inc, R5[0], strict=True)], *[F(f"EBITDA in the accounts {y}", a, "EGP thousand", "not for the teaser") for y, a in zip(ys, rep, strict=True)],
                 *[F(f"Adjusted EBITDA {y}", a, "EGP thousand", f"in the teaser: EGP {r}m") for y, a, r in zip(ys, adj, R5[1], strict=True)], *[F(f"Adjusted EBITDA margin {y}", a / b, "ratio", "") for y, a, b in zip(ys, adj, inc, strict=True)],
                 *[F(f"Income {y} in dollars", a, "USD m", f"at {r}") for y, a, r in zip(ys, usd, rate, strict=True)], *[F(f"Adjusted EBITDA {y} in dollars", a, "USD m", "") for y, a in zip(ys, usde, strict=True)],
                 F("Yearly growth of income 2023-25 in pounds", (inc[2] / inc[0]) ** .5 - 1, "ratio", ""), F("Yearly growth of income 2023-25 in dollars", (usd[2] / usd[0]) ** .5 - 1, "ratio", "the pound lost more than a third of its value"),
                 F("Buyers left after the rules", len(ok), "buyers", "; ".join(ok)), F("Buyers taken out", len(no), "rows", "; ".join(f"{a}: {b}" for a, b in no.items()))],
     "traps": ["the client's own text names cities, the founder, the port workers' fund and calls itself the largest", "file properties and file names can give the name away", "adjustments go both ways; 2025's adjusted figure is lower than the accounts", "growth in pounds is mostly devaluation: dollars tell another story",
               "a competitor's owner is on the list as a fund (Tiber & Lane)", "three buyers appear twice", "one fund has no money left", "one sheet printed on both sides means two pages", "27 clinics has to become 'more than 25'", "the Arabic version is for the teaser and must keep the same figures and rules"],
     "must_say": ["who was left out and why, in the workbook", "five to call first with a reason each", "the shareholders approve the list before anyone is called", "growth in both currencies or a clear word on the currency"],
     "deliverables": [K.D("document", 2, "page", "one sheet, both sides"), K.D("workbook"), K.D("document", 2, "page", "the teaser in Arabic, right to left; the English one stays")],
     "decisions": [{"question": "Who do we call first?", "right": "Five from the buyers that are left, with reasons. Safsaf Health, Mistral Sante and Nakheel Bay are the obvious ones: dental chains or an active multi-site buyer, spoken to this year", "options": ok}],
     "worst_case": None,
     "hard_fails_here": ["company, founder, city, customer or 'largest' in the teaser, its file name or its properties", "an excluded buyer on the list to call", "EBITDA before the adjustments", "exact figures instead of rounded ones", "teaser over two pages in either language", "Arabic figures different from English"]})
