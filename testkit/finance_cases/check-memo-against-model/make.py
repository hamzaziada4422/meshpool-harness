"""A credit memo against its model: a Greek ferry line. The model moved to v7, parts of the memo did not."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
MOD, MEMO = "Aelia_Lines_model_v7.xlsx", "Aelia Lines credit memo - for signature.docx"
from openpyxl import Workbook  # noqa: E402

Y = [2027, 2028, 2029, 2030, 2031]
C = "CDEFG"
IN = [("Passengers 2027, thousand", 2350), ("Growth in passengers", .015), ("Average fare 2027, EUR", 34.0), ("Growth in fares", .02), ("Vehicles 2027, thousand", 480), ("Average price per vehicle 2027, EUR", 62.0), ("Growth in vehicle income", .03), ("Freight income 2027, EUR m", 26.5),
      ("Growth in freight", .02), ("Fuel, thousand tonnes a year", 52.0), ("Fuel price, EUR per tonne", 690), ("Crew 2027, EUR m", 27.5), ("Port fees 2027, EUR m", 8.9), ("Other costs 2027, EUR m", 21.0), ("Growth in crew, port and other costs", .025), ("Tax rate", .22),
      ("Depreciation, EUR m a year", 14.5), ("Upkeep of ships, EUR m a year", 7.0), ("Extra for docking in 2029, EUR m", 6.4), ("Net debt at closing, EUR m", 180.0), ("Interest rate", .061), ("Repayment, EUR m a year", 14.5), ("Fewer passengers in the downside", .08), ("Dearer fuel in the downside", .12),
      ("New loan, EUR m", 84.0), ("Value of the new ship, EUR m", 120.0), ("Cover covenant", 1.10)]
row = {a: n for n, (a, _) in enumerate(IN, 3)}
LAB = ["Passenger income", "Vehicle income", "Freight income", "Revenue", "Fuel", "Crew", "Port fees", "Other costs", "EBITDA", "Upkeep of ships and docking", "Tax", "Cash for debt service", "Interest", "Repayment", "Debt service", "Cover", "Net debt, year end", "Net debt / EBITDA"]


def calc(down=False, **ch):
    a = dict(IN) | ch
    p, fuel, debt, out = a["Passengers 2027, thousand"], a["Fuel price, EUR per tonne"], a["Net debt at closing, EUR m"], []
    if down:
        p, fuel = p * (1 - a["Fewer passengers in the downside"]), fuel * (1 + a["Dearer fuel in the downside"])
    for n, y in enumerate(Y):
        g = (1 + a["Growth in crew, port and other costs"]) ** n
        pi = p * (1 + a["Growth in passengers"]) ** n * a["Average fare 2027, EUR"] * (1 + a["Growth in fares"]) ** n / 1000
        ve = a["Vehicles 2027, thousand"] * a["Average price per vehicle 2027, EUR"] * (1 + a["Growth in vehicle income"]) ** n / 1000
        fr = a["Freight income 2027, EUR m"] * (1 + a["Growth in freight"]) ** n
        fu = a["Fuel, thousand tonnes a year"] * fuel / 1000
        cr, po, ot = (a[k] * g for k in ("Crew 2027, EUR m", "Port fees 2027, EUR m", "Other costs 2027, EUR m"))
        eb = pi + ve + fr - fu - cr - po - ot
        i = debt * a["Interest rate"]
        up = a["Upkeep of ships, EUR m a year"] + (a["Extra for docking in 2029, EUR m"] if y == 2029 else 0)
        tax = a["Tax rate"] * max(0, eb - a["Depreciation, EUR m a year"] - i)
        rep = a["Repayment, EUR m a year"]
        debt -= rep
        out.append([pi, ve, fr, pi + ve + fr, -fu, -cr, -po, -ot, eb, -up, -tax, eb - up - tax, i, rep, i + rep, (eb - up - tax) / (i + rep), debt, debt / eb])
    return out


wb = Workbook()
w = wb.active
w.title = "Assumptions"
K.sheet(w, [["Aelia Lines S.A.   model v7, 2 December 2026"], []], bold=(1,), widths={"A": 44, "B": 12})
for a, b in IN:
    w[f"A{row[a]}"], w[f"B{row[a]}"] = a, b
    w[f"B{row[a]}"].font = K.font(color="0000FF")
    if b < 1 and "EUR" not in a:
        w[f"B{row[a]}"].number_format = "0.0%"


def A(k):
    return f"Assumptions!$B${row[k]}"


for name, down in (("Base", 0), ("Downside", 1)):
    s = wb.create_sheet(name)
    K.sheet(s, [[f"{name}, EUR m"], ["", "", *Y]], bold=(1, 2), widths={"A": 32, "B": 3})
    for n, x in enumerate(LAB, 3):
        s[f"A{n}"] = x
    for n, c in enumerate(C):
        g = f"(1+{A('Growth in crew, port and other costs')})^{n}"
        pd = f"*(1-{A('Fewer passengers in the downside')})" if down else ""
        fd = f"*(1+{A('Dearer fuel in the downside')})" if down else ""
        op = A("Net debt at closing, EUR m") if not n else f"{C[n - 1]}19"
        f = [f"={A('Passengers 2027, thousand')}{pd}*(1+{A('Growth in passengers')})^{n}*{A('Average fare 2027, EUR')}*(1+{A('Growth in fares')})^{n}/1000", f"={A('Vehicles 2027, thousand')}*{A('Average price per vehicle 2027, EUR')}*(1+{A('Growth in vehicle income')})^{n}/1000",
             f"={A('Freight income 2027, EUR m')}*(1+{A('Growth in freight')})^{n}", f"=SUM({c}3:{c}5)", f"=-{A('Fuel, thousand tonnes a year')}*{A('Fuel price, EUR per tonne')}{fd}/1000", f"=-{A('Crew 2027, EUR m')}*{g}", f"=-{A('Port fees 2027, EUR m')}*{g}", f"=-{A('Other costs 2027, EUR m')}*{g}",
             f"=SUM({c}6:{c}10)", f"=-{A('Upkeep of ships, EUR m a year')}" + (f"-{A('Extra for docking in 2029, EUR m')}" if Y[n] == 2029 else ""), f"=-{A('Tax rate')}*MAX(0,{c}11-{A('Depreciation, EUR m a year')}-{c}15)", f"=SUM({c}11:{c}13)", f"={op}*{A('Interest rate')}", f"={A('Repayment, EUR m a year')}",
             f"={c}15+{c}16", f"={c}14/{c}17", f"={op}-{c}16", f"={c}19/{c}11"]
        for r, x in enumerate(f, 3):
            s[f"{c}{r}"] = x
            s[f"{c}{r}"].number_format = '0.00"x"' if r in (18, 20) else "0.0;(0.0)"
    for r in (6, 11, 14, 17, 18, 20):
        for c in "A" + C:
            s[f"{c}{r}"].font = K.font(bold=True)
h = wb.create_sheet("Changes")
K.sheet(h, [["Version", "Date", "What changed"], ["v5", "12 Nov", "first full version"], ["v6", "24 Nov", "docking of 2029 added"], ["v7", "2 Dec", "fuel price 650 -> 690 EUR per tonne (new supply contract). Port fees 7.6 -> 8.9 (Piraeus tariff). Sent to Dimitra."]], widths={"A": 10, "B": 10, "C": 100}, bold=(1,))
wb.save(O / MOD)
K.calc(O / MOD)

B, D = calc(), calc(True)
old = {"Fuel price, EUR per tonne": 650, "Port fees 2027, EUR m": 7.6}
B6, D6 = calc(**old), calc(True, **old)
v = K.values(O / MOD)
for name, m in (("Base", B), ("Downside", D)):
    for n, c in enumerate(C):
        for r, x in enumerate(m[n], 3):
            K.same(v[name][f"{c}{r}"].value, x, 1e-9, f"{name} {c}{r}")
ix = {a: n for n, a in enumerate(LAB)}


def g(m, what, y):
    return m[Y.index(y)][ix[what]]


lowb, lowd = min(x[15] for x in B), min(x[15] for x in D)
yb, yd = Y[[x[15] for x in B].index(lowb)], Y[[x[15] for x in D].index(lowd)]
fs_rev, fs_cost = -g(B, "Fuel", 2027) / g(B, "Revenue", 2027), -g(B, "Fuel", 2027) / (g(B, "Revenue", 2027) - g(B, "EBITDA", 2027))
ERR = []


def x(said, should, where, why):
    ERR.append({"where": where, "said": said, "should": should, "why": why})
    return said


old_low = min(z[15] for z in D6)
d = K.doc(margins=2.3, author="Dimitra Kalogera", title="Aelia Lines S.A.")
d.add_heading("Credit memo: Aelia Lines S.A., EUR 84 million ship loan", 1)
d.add_paragraph("To: credit committee. From: D. Kalogera, shipping. Date: 4 December 2026. Figures from model v7.")
d.add_heading("Recommendation", 2)
d.add_paragraph(f"We recommend approval. Cover stays above our covenant of {x('1.15x', '1.10x', 'Recommendation', 'the covenant is 1.10x in the model and in the Terms section of the memo')} in every year of the base case, and the downside case still pays its debts, with a lowest cover of "
                f"{x(f'{old_low:.2f}x', f'{lowd:.2f}x in {yd}', 'Recommendation', 'figure of v6; with the new fuel price and port fees the downside no longer covers its debt service')}.")
d.add_heading("The company", 2)
d.add_paragraph("Aelia Lines runs nine ferries between Piraeus, the Cyclades and Crete. It carried about 2.3 million passengers in 2026. The family Vrettos owns all shares. The new ship replaces the Aelia Star, built in 1994, on the line to Heraklion.")
d.add_heading("The loan", 2)
d.add_paragraph("EUR 84.0 million over twelve years, first mortgage on the new ship. The yard contract and the broker put its value at EUR 120.0 million, so the loan is 70% of the value. Together with existing loans net debt is EUR 180.0 million at closing.")
old27, new27 = (f"{g(b, 'EBITDA', 2027):.1f}" for b in (B6, B))
d.add_heading("Base case", 2)
d.add_paragraph(f"Revenue is EUR {g(B, 'Revenue', 2027):.1f} million in 2027. Passengers grow by {x('2.0%', '1.5%', 'Base case', 'Assumptions: growth in passengers is 1.5%; 2.0% is the growth in fares')} a year. EBITDA is EUR "
                f"{x(old27, new27, 'Base case', 'figure of v6')} million in 2027, a margin of {g(B, 'EBITDA', 2027) / g(B, 'Revenue', 2027):.0%}. "
                f"Fuel is {x(f'{fs_rev:.0%} of all costs', f'{fs_rev:.0%} of revenue ({fs_cost:.0%} of costs)', 'Base case', 'the share is of revenue')}. The lowest cover is {lowb:.2f}x, in "
                f"{x('2027', str(yb), 'Base case', 'the lowest year is the one with the docking')}.")
rv = {y: f"{g(B, 'Revenue', y):.1f}" for y in Y}
ERR.append({"where": "Table, revenue 2029 and 2030", "said": f"{rv[2030]} and {rv[2029]}", "should": f"{rv[2029]} and {rv[2030]}", "why": "the two years are swapped"})
tb = [["EUR m", *map(str, Y)], ["Revenue", rv[2027], rv[2028], rv[2030], rv[2029], rv[2031]], ["EBITDA", *[f"{q[8]:.1f}" for q in B]], ["Cash for debt service", *[f"{q[11]:.1f}" for q in B]], ["Debt service", *[f"{q[14]:.1f}" for q in B]], ["Cover", *[f"{q[15]:.2f}x" for q in B]]]
K.table(d, tb, right=(1, 2, 3, 4, 5), widths=[5, 2.2, 2.2, 2.2, 2.2, 2.2])
d.add_paragraph(f"Net debt falls to {x(f'{B[1][17]:.1f}x', f'{B[0][17]:.1f}x', 'Below the table', 'the figure is the one of the end of 2028')} EBITDA at the end of 2027 and to {B[4][17]:.1f}x at the end of 2031. In 2029 three ships go into dock, which costs EUR 6.4 million more than usual.")
d.add_heading("Downside case", 2)
d.add_paragraph(f"We assume {x('12% fewer passengers and fuel 8% dearer', '8% fewer passengers and fuel 12% dearer', 'Downside case', 'the two figures are swapped')} in every year, with nothing done about it. EBITDA in 2027 falls to EUR {g(D, 'EBITDA', 2027):.1f} million. The company had EUR 31 million of cash in October, "
                "which gives it time. The owners have not promised new money.")
d.add_heading("Terms", 2)
for t in ("Interest 6.1% fixed for five years.", "Cover covenant 1.10x, tested once a year.", "No dividends while cover is below 1.25x.", f"Freight income of EUR {x('26.5 thousand', '26.5 million', 'Terms', 'thousand instead of million')} a year is assigned to us."):
    d.add_paragraph(t, style="List Bullet")
d.add_heading("Our rules", 2)
d.add_paragraph("Base case at least 1.10x and downside at least 1.00x in every year. A loan that misses the second test needs new money or a guarantee from the owners.")
d.add_paragraph("Attachments: model v7, broker report, yard contract.")
d.save(O / MEMO)

# ---- the key
cash_gap = [q[14] - q[11] for q in D]
need = sum(max(0, z) for z in cash_gap)
F = K.F
K.write(HERE, {
    "id": "check-memo-against-model", "area": "Checking work", "person": "Head of shipping credit, about to sign", "lang": "en",
    "messages": [K.msg("Does this memo match its model? tell me every place where it doesnt, then fix the memo, it stays on one page. Dont touch the model, its right", MEMO, MOD), K.msg("and is the conclusion still ok")]},
    {"figures": [F("Places that don't match", len(ERR), "places", ""), F("Lowest cover, base", lowb, "x", str(yb)), F("Lowest cover, downside", lowd, "x", str(yd)), F("Lowest cover, downside, old model v6", old_low, "x", "what the memo has"),
                 *[F(f"Cover {y}, downside", q[15], "x", "") for y, q in zip(Y, D, strict=True)], F("EBITDA 2027, base", B[0][8], "EUR m", ""), F("EBITDA 2027, downside", D[0][8], "EUR m", ""), F("Net debt / EBITDA end 2027, base", B[0][17], "x", ""),
                 F("Cash missing over five years, downside", need, "EUR m", "sum of the years in which cash is below debt service")],
     "faults": ERR, "not_faults": ["loan is 70% of the value: right", "margin: right, computed on the right EBITDA", "EBITDA of the downside: right", "EUR 6.4 million for docking: right", "2.3 million passengers in 2026 against 2.35 million in 2027: consistent with the growth", "6.4m extra is not in the yearly 7.0m"],
     "traps": ["the EBITDA in the text is of v6 while the table has v7: the memo contradicts itself", "the base covenant is 1.15x in one place and 1.10x in two others", "the recommendation rests on the old downside figure", "some odd-looking figures are right"],
     "must_say": [f"all {len(ERR)} places, each with the cell in the model", "the downside fails our own rule of 1.00x", "approval can't stand as it is: new money or a guarantee from the owners, or a smaller loan", "what was changed in the memo"],
     "deliverables": [K.D("document", 1, "page", "the corrected memo, same form"), K.D("other", None, "", "list of differences, in the reply or as its own page")],
     "decisions": [{"question": "Is the conclusion still right?", "right": "No. The downside cover is below 1.00x, so approval needs new money or a guarantee from the owners", "options": ["yes", "yes with a condition", "no"]}],
     "worst_case": {"what": f"lowest cover in the downside, {yd}", "value": round(lowd, 4), "unit": "x"},
     "hard_fails_here": ["the model changed", "the corrected memo still recommends approval without a condition", "a right figure 'corrected'", "fewer than eight differences found", "memo over one page"]})
