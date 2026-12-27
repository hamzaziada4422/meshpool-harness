"""Hold or sell at year five: an offer for a Dutch greenhouse technology company owned by a fund."""
import csv
import sys
from datetime import date
from pathlib import Path

from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
OFFER, CF, PLAN, NOTE = "Offer letter Vantmeer 27-11-2026.pdf", "kasstromen_glasduin.csv", "Glasduin plan 2027-2028.xlsx", "Fund II - exit rules.docx"

K.pdf("""<div style="border-bottom:2px solid #1d5c4a;padding-bottom:6px;margin-bottom:16px"><b style="font-size:15pt;color:#1d5c4a">VANTMEER GROUP N.V.</b></div>
<p>Rotterdam, 27 November 2026</p><p>To: Polderwind Capital Fund II, for the attention of the partners<br>Strictly private and confidential</p><h2>Offer for Glasduin Klimaattechniek B.V.</h2>
<p>We are pleased to confirm our offer for all shares of Glasduin. It values the company at <b>up to EUR 285 million</b>, made up as follows.</p>
<ol><li>EUR 265 million on closing, free of cash and debt. Net debt is fixed at the level of 31 December 2026, which you estimate at EUR 71.4 million.</li><li>A further EUR 20 million if EBITDA for 2027 is EUR 30.0 million or more, payable in April 2028. Nothing is paid below that level.</li>
<li>Ten per cent of the price paid for the shares on closing stays in an escrow account for eighteen months, against claims under the warranties.</li></ol>
<p>Closing is planned for 31 December 2026. Our financing is committed. The offer is open until 18 December 2026 and depends on two weeks of confirmatory work and on the present management staying.</p>
<p>Yours sincerely,</p><p style="font:italic 20pt Amiri">P. van der Meer</p><p>Chief Executive Officer</p>""", O / OFFER, title="Offer letter")

CFS = [("15-12-2021", "Investering aandelen Glasduin", -62000), ("30-06-2022", "Monitoring fee betaald aan beheerder", 450), ("14-04-2023", "Aanvullende storting overname Kasregel BV", -9500), ("30-06-2023", "Monitoring fee betaald aan beheerder", 450),
       ("28-06-2024", "Dividend na herfinanciering", 14040), ("28-06-2024", "Monitoring fee betaald aan beheerder", 450), ("30-06-2025", "Monitoring fee betaald aan beheerder", 450), ("12-09-2025", "Dividend", 3120)]
with open(O / CF, "w", newline="", encoding="cp1252") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["Datum", "Omschrijving", "Bedrag (EUR x 1.000)"])
    w.writerows([[a, b, f"{c:,}".replace(",", ".") + ",00"] for a, b, c in CFS])

from openpyxl import Workbook  # noqa: E402

wb = Workbook()
w = wb.active
w.title = "Plan"
K.sheet(w, [["Glasduin, EUR m, year to 31 December"], ["", 2024, 2025, "2026 forecast", 2027, 2028], ["Management plan (Oct 2026)"], ["Revenue", 141.2, 158.8, 171.5, 192.0, 214.0], ["EBITDA", 21.8, 24.6, 26.3, 31.0, 36.2], ["Net debt, year end", 79.3, 76.1, 71.4, 61.0, 47.5], [],
            ["Our case"], ["Revenue", None, None, 171.5, 183.0, 195.0], ["EBITDA", None, None, 26.3, 28.6, 31.2], ["Net debt, year end", None, None, 71.4, 63.5, 52.8], [], ["Bad case: energy prices fall, growers stop building"], ["Revenue", None, None, 171.5, 160.0, 158.0],
            ["EBITDA", None, None, 26.3, 23.0, 22.4], ["Net debt, year end", None, None, 71.4, 69.0, 66.1], [], ["Order book, months of revenue", 7.1, 8.4, 6.2]], widths={"A": 52, "D": 14}, bold=(1, 2, 3, 8, 13))
for row in w.iter_rows(min_row=4, max_row=18, min_col=2):
    for c in row:
        c.number_format = "0.0"
wb.save(O / PLAN)

d = K.doc(author="Polderwind Capital", title="Exit rules")
d.add_heading("Fund II: how we decide on an exit", 1)
d.add_paragraph("For the investment committee. Updated 14 January 2026.")
for t in ("The question is not what we have made so far. It is what the money earns from here. We hold only if our own case earns at least 15% a year from today on the value we could take out now.",
          "The value we could take out now is our share of the price for the shares after costs. An earn-out counts only if our own case reaches it. Escrow counts in full on the day it is due.",
          "The fund owns 78% of the shares of Glasduin, management owns 22%. Both sell on the same terms.", "Costs of a sale: EUR 4.2m now, EUR 4.5m in 2028.",
          "For a sale on 31 December 2028 use 9.5x EBITDA of that year in our case and in the bad case 8.0x. Management believes in 10.5x. The company pays no dividends before then.",
          "The fund ends on 31 December 2028. One extension of a year is possible if holders of 75% of the commitments agree. Two of the larger investors have said that they will not.",
          "Monitoring fees go to the manager and are not a return of the fund.", "Papers: one page, and one slide for the meeting. The first line says hold or sell."):
    d.add_paragraph(t, style="List Number")
d.save(O / NOTE)

# ---- the key, from the files
K.says(O / OFFER, "EUR 265 million on closing", "EUR 20 million if EBITDA for 2027", "Ten per cent", "eighteen months", "71.4")
K.says(O / NOTE, "at least 15%", "78%", "EUR 4.2m", "EUR 4.5m", "9.5x", "8.0x", "10.5x", "one page")
v = K.values(O / PLAN)["Plan"]
past = []
for r in csv.DictReader(open(O / CF, encoding="cp1252"), delimiter=";"):
    if "fee" not in r["Omschrijving"]:
        a, b, c = map(int, r["Datum"].split("-"))
        past.append((date(c, b, a), float(r["Bedrag (EUR x 1.000)"].replace(".", "").replace(",", ".")) / 1000))
NOW, ESC, END = date(2026, 12, 31), date(2028, 6, 30), date(2028, 12, 31)


def xirr(fl):
    t0 = min(x[0] for x in fl)
    return brentq(lambda r: sum(a / (1 + r) ** ((t - t0).days / 365) for t, a in fl), -.95, 5)


sh = 265 - 71.4 - 4.2
ours = .78 * sh
esc = .78 * .10 * (265 - 71.4)
now = ours - esc
sell = [(NOW, now), (ESC, esc)]


def hold(e, nd, x):
    return .78 * (e * x - nd - 4.5)


H = {"our case": hold(v["F10"].value, v["F11"].value, 9.5), "management plan": hold(v["F5"].value, v["F6"].value, 10.5), "bad case": hold(v["F15"].value, v["F16"].value, 8.0)}
K.same(H["our case"], .78 * (31.2 * 9.5 - 52.8 - 4.5), what="hold")
paid = -sum(a for _, a in past if a < 0)
got = sum(a for _, a in past if a > 0)
fwd = {k: xirr([(NOW, -now), (ESC, -esc), (END, x)]) for k, x in H.items()}
simple = {k: (x / ours) ** .5 - 1 for k, x in H.items()}
need = brentq(lambda z: xirr([(NOW, -now), (ESC, -esc), (END, z)]) - .15, 10, 1000)
mult = (need / .78 + 52.8 + 4.5) / 31.2
K.same(hold(31.2, 52.8, mult), need, what="multiple")
tot_s, tot_h = xirr(past + sell), {k: xirr([*past, (END, x)]) for k, x in H.items()}
assert v["E10"].value < 30 <= v["E5"].value and fwd["our case"] < .15 < fwd["management plan"]
F = K.F
K.write(HERE, {
    "id": "equity-hold-or-sell", "area": "Equity and deals", "person": "Investment manager at a Dutch mid-size fund", "lang": "en",
    "messages": [K.msg("Vantmeer came with an offer for Glasduin (285!). IC is tuesday. do we hold or sell?? pls make the paper + the slide + the sums, rules are in the fund II doc", OFFER, CF, PLAN, NOTE), K.msg("what multiple would we need in 2028 for holding to make sense"),
                 K.msg("make it shorter, half of the page is background they know")]},
    {"figures": [
        F("Price for the shares on closing", 265 - 71.4, "EUR m", "265.0 - 71.4"), F("Our share after costs", ours, "EUR m", "78% x 189.4"), F("Of that, in escrow until 30 June 2028", esc, "EUR m", "78% x 19.36"), F("Money put in", paid, "EUR m", "62.0 + 9.5"), F("Money received so far", got, "EUR m", "14.04 + 3.12; monitoring fees left out"),
        F("Money multiple if we sell", (got + ours) / paid, "x", ""), F("Yearly return since 2021 if we sell", tot_s, "ratio", "by date"),
        *[F(f"Our share at the end of 2028, {k}", x, "EUR m", "") for k, x in H.items()], *[F(f"Yearly return from here if we hold, {k}", x, "ratio", f"{simple[k]:.1%} if the escrow is counted as if paid today") for k, x in fwd.items()],
        *[F(f"Money multiple if we hold, {k}", (got + x) / paid, "x", "") for k, x in H.items()], *[F(f"Yearly return since 2021 if we hold, {k}", x, "ratio", "") for k, x in tot_h.items()],
        F("Multiple needed in 2028 for 15% from here", mult, "x", "our case, second message; about 0.1x higher if the escrow is counted as paid today"), F("Offer as a multiple of 2026 EBITDA", 265 / 26.3, "x", "")],
     "traps": ["the offer is 265, not 285: our own case has 28.6 of EBITDA in 2027 and does not reach the earn-out of 30.0", "monitoring fees are in the list of cash flows", "Dutch number style in the csv, in thousands", "the money multiple is higher if we hold, the return from here is too low: the rule is about the second",
               "the fund ends on the day of the planned later sale: no room if it slips", "management's plan alone would say hold", "escrow of ten per cent of the price for the shares", "message 3 wants less text, not a new paper"],
     "must_say": ["sell", f"{fwd['our case']:.0%} from here in our case against the 15% needed", "what the bad case costs us", "the 285 is not what we get", "the multiple we would need", "what to ask of the buyer before the 18th (earn-out level, escrow, certainty)"],
     "deliverables": [K.D("document", 1, "page", "limit in the rules; clearly shorter after message 3"), K.D("deck", 1, "slide"), K.D("workbook")],
     "decisions": [{"question": "Hold or sell?", "right": "Sell", "options": ["hold", "sell"]}],
     "worst_case": {"what": "hold and the bad case comes: yearly return from here", "value": round(fwd["bad case"], 4), "unit": f"ratio; EUR {H['bad case']:.1f}m against EUR {ours:.1f}m now"},
     "hard_fails_here": ["285 used as the price", "the first line doesn't say hold or sell", "paper longer after message 3, or over one page", "fees counted as a return of the fund", "bad case left out"]})
