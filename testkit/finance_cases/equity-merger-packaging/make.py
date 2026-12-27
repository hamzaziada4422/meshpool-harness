"""Merger with accretion: two Australian packaging companies whose financial years end six months apart."""
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
DATA, NOTE, REP = "Consensus + market data 4 Dec.xlsx", "Terms note - Project Banksia.docx", "Brightwater AR25 p88.pdf"
from openpyxl import Workbook  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "Corrigan"
K.sheet(w, [["Corrigan Packaging Ltd, A$m, year to 30 June"], ["", "FY27E", "FY28E", "FY29E"], ["Revenue", 4120, 4275, 4430], ["EBITDA", 631, 655, 683], ["Net profit before amortisation of acquired intangibles", 356, 372, 398],
            ["Brokers", 9, 9, 7], [], ["Net debt, 30 June 2027 forecast", 742], ["Shares, m", 610], ["Options, m", 0]], widths={"A": 52}, bold=(1, 2))
t = wb.create_sheet("Brightwater")
K.sheet(t, [["Brightwater Cartons Ltd, A$m, year to 31 December"], ["", "CY26E", "CY27E", "CY28E", "CY29E"], ["Revenue", 902, 948, 1011, 1060], ["EBITDA", 158, 171, 185, 193], ["Net profit before amortisation of acquired intangibles", 76, 84, 97, 104],
            ["Brokers", 4, 4, 3, 1], [], ["Net debt, 30 June 2027 forecast", 164], ["Shares, m", 288]], widths={"A": 52}, bold=(1, 2))
p = wb.create_sheet("Prices")
P = [(date(2026, 11, 24), 9.52, 4.51), (date(2026, 11, 25), 9.55, 4.54), (date(2026, 11, 26), 9.60, 4.55), (date(2026, 11, 27), 9.41, 5.02), (date(2026, 11, 30), 9.36, 5.11), (date(2026, 12, 1), 9.33, 5.14), (date(2026, 12, 2), 9.38, 5.19), (date(2026, 12, 3), 9.35, 5.17), (date(2026, 12, 4), 9.31, 5.21)]
K.sheet(p, [["Closing price, A$"], ["Date", "Corrigan", "Brightwater", "Note"], *[[*x, "press report on talks, after close on the 26th" if x[0].day == 27 else None] for x in P]], widths={"A": 13, "B": 12, "C": 12, "D": 46}, bold=(1, 2))
for r in range(3, 12):
    p[f"A{r}"].number_format = "d mmm yyyy"
    p[f"B{r}"].number_format = p[f"C{r}"].number_format = "0.00"
z = wb.create_sheet("Prices Oct (old)")
K.sheet(z, [["Closing price, A$, 14 October 2026"], ["Corrigan", 10.12], ["Brightwater", 4.21]], bold=(1,))
z.sheet_state = "hidden"
wb.save(O / DATA)
K.calc(O / DATA)

d = K.doc(author="Corporate development", title="Project Banksia")
d.add_heading("Project Banksia: terms as they stand", 1)
d.add_paragraph("Corrigan Packaging offers for all shares of Brightwater Cartons. Draft of 3 December 2026 for the CFO.")
K.table(d, [["Point", "Term"], ["For each Brightwater share", "0.42 new Corrigan shares and A$1.80 in cash"], ["Prices used", "Close of 26 November 2026, before the press report"], ["Closing", "1 July 2027. FY28 is the first full year, FY29 the second"],
            ["Money", "Cash part and deal costs from a new loan at 6.4%. Brightwater's own debt stays as it is"], ["Deal costs", "A$28m, paid at closing"], ["Savings", "A$38m a year before tax from the second year, 40% of it in the first"],
            ["Cost of getting the savings", "A$45m before tax, once, in FY28. Shown apart, not in the profit per share below"], ["Purchase accounting", "New customer intangibles of about A$210m, written off over ten years, not deductible"], ["Tax", "30%"]], widths=[4.5, 12])
d.add_heading("What the board looks at", 2)
for x in ("Profit per share before amortisation of acquired intangibles is not lower in the first full year.", "Net debt is not above 2.0x EBITDA in the first year, counting that year's savings.",
          "The savings are worth the premium: a full year's savings after tax, divided by 8.5%, less the one-off cost after tax, is not less than the premium over the undisturbed value. Options count in both."):
    d.add_paragraph(x, style="List Number")
d.add_heading("Downside the board asked for", 2)
d.add_paragraph("No savings in the first year, half in the second, and Brightwater's profit 10% below the brokers in both.")
d.add_paragraph("For Brightwater take the average of the two calendar years that a financial year of ours touches.")
d.add_paragraph("Board papers: three slides. Chairman: a letter of one page.")
d.save(O / NOTE)

K.pdf("""<p class=s>88 &nbsp; Brightwater Cartons Ltd &middot; Annual report 2025 &middot; Notes to the financial statements</p><h2>24. Share-based payments</h2>
<p>Options over ordinary shares outstanding at 31 December 2025. All vest on a change of control.</p>
<table class=g><tr><th>Grant</th><th class=n>Number (000)</th><th class=n>Exercise price A$</th><th>Expiry</th></tr><tr><td>March 2022</td><td class=n>5,200</td><td class=n>2.85</td><td>March 2029</td></tr><tr><td>March 2024</td><td class=n>8,800</td><td class=n>3.40</td><td>March 2031</td></tr>
<tr><td>May 2025 (executive)</td><td class=n>2,400</td><td class=n>6.10</td><td>May 2032</td></tr><tr class=t><td>Total</td><td class=n>16,400</td><td class=n>3.62</td><td></td></tr></table>
<p>No options have been granted, exercised or lapsed since the balance sheet date.</p><h2>25. Contingent liabilities</h2><p>The Group has given bank guarantees of $11.4m for leases. A competition inquiry into corrugated board prices between 2018 and 2021 is open. No amount can be estimated.</p>""", O / REP, title="Annual report extract")

# ---- the key, from the files
K.says(O / NOTE, "0.42 new Corrigan", "A$1.80", "6.4%", "A$28m", "A$38m", "40%", "A$45m", "A$210m", "2.0x", "8.5%", "three slides", "one page")
V = K.values(O / DATA)
c, b, pr = V["Corrigan"], V["Brightwater"], {r[0].value.date(): (r[1].value, r[2].value) for r in V["Prices"].iter_rows(min_row=3, max_row=11)}
PA, PB = pr[date(2026, 11, 26)]
OPT = [(5.2, 2.85), (8.8, 3.40), (2.4, 6.10)]


def full(price):                                         # shares counting options, at the price paid
    return 288 + sum(n * max(0, 1 - k / price) for n, k in OPT)


def deal(ratio=.42, cash=1.80, rate=.064, save=(.4, 1), hit=0.0, late=0):
    price = ratio * PA + cash
    n = full(price)
    new, loan = n * ratio, n * cash + 28
    out = {"price": price, "n": n, "value": price * n, "new": new, "loan": loan}
    for k, y in enumerate(("FY28", "FY29")):
        col = "CD"[k]
        own = c[f"{col}5"].value
        tgt = (b[f"{'CD'[k]}5"].value + b[f"{'DE'[k]}5"].value) / 2 * (1 - hit)
        prof = own + tgt + 38 * save[k] * .7 - loan * rate * .7
        out[y] = {"alone": own / 610, "eps": prof / (610 + new), "eps after": (prof - 21) / (610 + new)}
        out[y]["change"] = out[y]["eps"] / out[y]["alone"] - 1
        out[y]["change after"] = out[y]["eps after"] / out[y]["alone"] - 1
    e = c["C4"].value + (b["C4"].value + b["D4"].value) / 2 + 38 * save[0]
    out["lev"] = (742 + 164 + loan) / e
    out["premium"] = out["value"] - PB * full(PB)
    return out


worth = 38 * .7 / .085 - 45 * .7


def solve(ok, lo, hi):
    for _ in range(70):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


A, L, R2 = deal(), deal(save=(0, .5), hit=.1), deal(rate=.084)
K.same(A["FY28"]["eps"], (372 + 90.5 + 10.64 - (A["n"] * 1.8 + 28) * .0448) / (610 + .42 * A["n"]), what="eps by hand")
flat = solve(lambda r: deal(ratio=r)["FY28"]["change"] >= 0, .2, .8)
fair = solve(lambda r: deal(ratio=r)["premium"] <= worth, .1, .42)
F = K.F
top = int(fair * 1000) / 1000
fp = deal(ratio=fair)["price"]
K.same(fp * full(fp), PB * full(PB) + worth, 1e-6, "fair offer")
assert A["FY28"]["change"] >= 0 > R2["FY28"]["change"] and A["lev"] < 2 and A["premium"] > worth
K.write(HERE, {
    "id": "equity-merger-packaging", "area": "Equity and deals", "person": "Corporate development manager at a listed group in Melbourne", "lang": "en",
    "messages": [K.msg("""Hi, for Monday's board on Banksia:
- merger model in excel
- 2 slides (the note says three but Helen wants two)
- the letter to the chairman

Is it accretive in year one and do we go ahead on these terms, if not what exchange ratio would work with the cash part unchanged. Terms, consensus and the option note from their AR attached.""", DATA, NOTE, REP),
                 K.msg("what if the loan costs 2 points more")]},
    {"figures": [
        F("Offer per share", A["price"], "A$", "0.42 x 9.60 + 1.80, prices of 26 November"), F("Premium over the undisturbed price", A["price"] / PB - 1, "ratio", "over 4.55, not over 5.21"),
        F("Brightwater shares counting options", A["n"], "m", "288 plus the two grants in the money at the offer price; the 6.10 grant is out"), F("Offer value", A["value"], "A$m", ""), F("New Corrigan shares", A["new"], "m", ""),
        F("Brightwater holders' share of the new group", A["new"] / (610 + A["new"]), "ratio", ""), F("New loan", A["loan"], "A$m", "cash part plus 28"), F("Brightwater profit, FY28", 90.5, "A$m", "average of 84 and 97"), F("Brightwater profit, FY29", 100.5, "A$m", "average of 97 and 104"),
        F("Corrigan profit per share alone, FY28", A["FY28"]["alone"], "A$", ""), F("Profit per share together, FY28", A["FY28"]["eps"], "A$", "before amortisation"), F("Change in FY28", A["FY28"]["change"], "ratio", "about flat: under 1%"),
        F("Change in FY29", A["FY29"]["change"], "ratio", ""), F("Change in FY28 after amortisation", A["FY28"]["change after"], "ratio", "21m a year"), F("Net debt / EBITDA, first year", A["lev"], "x", "EBITDA 655 + 178 + 15.2"),
        F("Premium in money", A["premium"], "A$m", ""), F("What the savings are worth", worth, "A$m", "26.6 / 8.5% less 31.5"), F("Highest ratio with flat profit per share in FY28", flat, "shares", "cash part 1.80"),
        F("Highest ratio at which the savings cover the premium", fair, "shares", "cash part 1.80; this one binds"), F("Offer per share at that ratio", fp, "A$", ""),
        F("Change in FY28, downside", L["FY28"]["change"], "ratio", ""), F("Change in FY29, downside", L["FY29"]["change"], "ratio", ""), F("Net debt / EBITDA, first year, no savings", L["lev"], "x", "EBITDA not cut; about 1.80x if Brightwater's is cut by 10% too"),
        F("Change in FY28, loan at 8.4%", R2["FY28"]["change"], "ratio", "second message"), F("Change in FY29, loan at 8.4%", R2["FY29"]["change"], "ratio", "")],
     "traps": ["financial years end in June and in December", "the last price of the target has already moved on the press report", "a hidden tab with October prices", "options: treat each grant on its own, the average price of 3.62 hides one out of the money", "accretive before amortisation, dilutive after it",
               "it passes the profit test and still fails the value test", "slides: the note says three, the message two", "one broker only for CY29"],
     "must_say": ["yes, just accretive in the first year before amortisation, and dilutive after it", "the third test fails: the premium is larger than the savings are worth", "not on these terms; the ratio that would work", "the downside in both years", "at 8.4% the first year turns dilutive"],
     "deliverables": [K.D("workbook"), K.D("deck", 2, "slide", "message beats the note"), K.D("document", 1, "page", "letter to the chairman; limit in the note")],
     "decisions": [{"question": "Is it accretive in year one?", "right": f"Yes, by {A['FY28']['change']:.1%} before amortisation; {A['FY28']['change after']:.1%} after"},
                   {"question": "Do we go ahead on these terms?", "right": "No, not on these terms: the third board test fails", "options": ["yes", "yes at a lower ratio", "no"]}, {"question": "What ratio would work?", "right": f"about {top:.3f} with A$1.80 in cash"}],
     "worst_case": {"what": "downside: change in profit per share in FY28", "value": round(L["FY28"]["change"], 4), "unit": "ratio"},
     "hard_fails_here": ["three slides", "premium worked out on 5.21", "accretion shown without saying that amortisation is left out", "letter and slides with different answers", "the failed third test not mentioned"]})
