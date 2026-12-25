"""Sum of the parts of a holding company in Johannesburg. "Same as last time": the length and the method are in the last note."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
OLD, RES, PX, MAIL = "Umbani note 27 May 2026.docx", "Umbani_interims_Sep26_p4-7.pdf", "jse_close_export.csv", "from Thandi.txt"

# ---- last time's note: one page
d = K.doc(size=9.5, margins=2, author="Equity research", title="Umbani Holdings")
d.add_paragraph("Karoo Securities | Diversified industrials | 27 May 2026")
d.add_heading("Umbani Holdings: fairly priced for now", 1)
d.add_paragraph("Rating: Neutral. Price R109.80. Value per share R118.40. Upside 7.8%.").runs[0].bold = True
d.add_paragraph("Umbani trades 21% below the sum of its parts. We think the gap can narrow to 15% but see nothing that forces it before the logistics unit is fixed. The stake in Zintle Telecom is more than half of the value, so the "
                "shares move with Zintle and not with the stores. We stay Neutral.")
old = [["R m", "Basis", "100%", "Share", "Value"], ["Kwela Stores", "6.5x EBITDA of 2,050", "13,325", "100%", "13,325"], ["Thaba Freight", "6.0x EBITDA of 1,180, less its own debt of 1,820", "5,260", "65%", "3,419"],
       ["Zintle Telecom (listed)", "742m shares at R78.20", "58,024", "29.1%", "16,885"], ["Property", "directors' valuation less 10%", "2,070", "100%", "2,070"], ["Head office", "6.0x yearly cost of 140", "", "", "-840"],
       ["Net debt without Thaba", "", "", "", "-6,360"], ["Sum of the parts", "", "", "", "28,499"], ["Per share, 204.6m shares", "", "", "", "R139.29"], ["After 15% holding discount", "", "", "", "R118.40"]]
K.table(d, old, right=(2, 3, 4), size=8.5, widths=[4.2, 6.6, 2, 1.8, 2.2])
d.add_paragraph("What would change our mind: a sale of Thaba, or Zintle paying a special dividend. Risks: store sales in a weak economy, the rand, a longer strike at Thaba.")
d.add_paragraph("Ratings: Overweight when our value is more than 15% above the price, Underweight when it is below the price, Neutral in between. Shares are counted without those the group holds itself. T. Mokoena, analyst.").runs[0].font.size = K.doc().styles["Normal"].font.size
d.save(O / OLD)
K.same(13325 + 3419 + 16885 + 2070 - 840 - 6360, 28499)
K.same(28499 / 204.6, 139.29, 1e-4)
K.same(139.29 * .85, 118.40, 1e-4)
K.same(742 * .291 * 78.2, 16885, 1e-4)

# ---- interim results
SEG = [("Kwela Stores", 11840, 10975, 21960, 1030, 940, 2050), ("Thaba Freight", 3210, 3395, 6720, 560, 610, 1180), ("Property", 118, 112, 226, 91, 88, 176), ("Head office", 0, 0, 0, -75, -70, -140)]
K.pdf(f"""<p class=s>Umbani Holdings Limited &middot; Unaudited interim results for the six months ended 30 September 2026</p>
<h2>Segment report, R million</h2><table><tr><th></th><th class=n colspan=3>Revenue</th><th class=n colspan=3>EBITDA</th></tr><tr><th></th><th class=n>6m Sep 26</th><th class=n>6m Sep 25</th><th class=n>Year Mar 26</th><th class=n>6m Sep 26</th><th class=n>6m Sep 25</th><th class=n>Year Mar 26</th></tr>
{''.join('<tr><td>' + a + '</td>' + ''.join(f'<td class=n>{("(" + format(-x, ",") + ")") if x < 0 else format(x, ",")}</td>' for x in r) + '</tr>' for a, *r in SEG)}</table>
<p>Thaba lost 23 working days to a strike in June and July.</p>
<h2>Net borrowings, R million</h2><table class=g><tr><th></th><th class=n>30 Sep 26</th><th class=n>31 Mar 26</th></tr><tr><td>Bonds and bank loans, holding company and Kwela</td><td class=n>5,115</td><td class=n>7,010</td></tr><tr><td>Loans of Thaba Freight (no recourse to the group)</td><td class=n>2,065</td><td class=n>1,985</td></tr>
<tr><td>Cash, holding company and Kwela</td><td class=n>(775)</td><td class=n>(650)</td></tr><tr><td>Cash, Thaba Freight</td><td class=n>(165)</td><td class=n>(165)</td></tr><tr class=t><td>Net borrowings</td><td class=n>6,240</td><td class=n>8,180</td></tr></table>
<p class=s>Lease liabilities of R3,480m are not included.</p>
<h2>Notes</h2><p>3. <b>Zintle Telecom.</b> In August 2026 the group sold 5.2 million shares in Zintle for R431m. It now holds 28.4% of the 742.0 million shares in issue (31 March 2026: 29.1%).</p>
<p>5. <b>Thaba Freight.</b> The group owns 65%. A pension fund owns the rest.</p>
<p>8. <b>Property.</b> The directors value the properties at R2,350m (31 March 2026: R2,300m).</p>
<p>9. <b>Share capital.</b> 214.6 million shares are in issue. A subsidiary holds 9.8 million of them.</p>
<p>11. <b>Medical aid for retired staff.</b> The obligation is R310m. There are no assets against it. A tax rate of 27% applies.</p>
<p>12. <b>After the period.</b> The board has asked advisers to look at "all options" for Thaba Freight.</p>""", O / RES, title="Interim results extract")

with open(O / PX, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, delimiter=";")
    w.writerows([["code", "name", "date", "close", "unit", "volume"], ["UMB", "UMBANI HLDGS", "2026-12-02", "10 385", "ZAc", "412 118"], ["UMB", "UMBANI HLDGS", "2026-12-03", "10 450", "ZAc", "388 904"], ["ZNT", "ZINTLE TELECOM", "2026-12-02", "8 390", "ZAc", "2 204 551"],
                 ["ZNT", "ZINTLE TELECOM", "2026-12-03", "8 455", "ZAc", "1 987 320"], ["ZNTP", "ZINTLE TELECOM PREF", "2026-12-03", "1 012,5", "ZAc", "12 400"], ["J203", "ALL SHARE", "2026-12-03", "98 214,7", "pts", ""]])
(O / MAIL).write_text("""Thandi Mokoena  15:41
Umbani, before I get on the plane:

- Kwela stays at 6.5x. Thaba down to 5.5x after the strike. last twelve months ebitda for both please, not the march year
- head office still 6x, last twelve months
- property same way as before
- put in the medical aid thing this time, after tax. clients keep asking
- holding discount to 18, they are still sitting on Thaba
- add a bad case under the table: Kwela at 5.0x and Zintle 25% lower. nothing else changes. discount same
- prices of the 3rd

If Thaba gets sold at our value what does that add per share if the discount then goes back to 15? one sentence is enough.
T
""", encoding="utf-8")

# ---- the key, from the files
K.says(O / RES, "28.4%", "742.0 million", "214.6 million", "9.8 million", "R310m", "R2,350m", "5,115", "2,065")
px = {(r["code"], r["date"]): float(r["close"].replace(" ", "").replace(",", ".")) / 100 for r in csv.DictReader(open(O / PX, encoding="utf-8"), delimiter=";") if r["unit"] == "ZAc"}
UM, ZN = px["UMB", "2026-12-03"], px["ZNT", "2026-12-03"]
ltm = {a: r[5] - r[4] + r[3] for a, *r in SEG}
SH = 214.6 - 9.8


def parts(kw=6.5, zn=ZN):
    return {"Kwela Stores": kw * ltm["Kwela Stores"], "Thaba Freight, 65%": .65 * (5.5 * ltm["Thaba Freight"] - (2065 - 165)), "Zintle Telecom, 28.4%": .284 * 742 * zn, "Property": .9 * 2350, "Head office": 6 * ltm["Head office"],
            "Net debt without Thaba": -(5115 - 775), "Medical aid after tax": -310 * .73}


B, L = parts(), parts(5.0, ZN * .75)
tot, low = sum(B.values()), sum(L.values())
v, vl = tot / SH * .82, low / SH * .82
K.same(tot, 6.5 * 2140 + .65 * (6215 - 1900) + 210.728 * 84.55 + 2115 - 870 - (6240 - 1900) - 226.3, what="sum by hand")
gain = tot / SH * .85 - v
assert v / UM - 1 > .15
F = K.F
K.write(HERE, {
    "id": "equity-sotp-holding", "area": "Equity and deals", "person": "Junior equity analyst in Johannesburg", "lang": "en",
    "messages": [K.msg("Umbani note, same as last time please but with the interims in. Thandis comments are in the txt. Do we stay neutral? need the workings in excel as well", OLD, RES, PX, MAIL), K.msg("just the numbers for the morning meeting. three lines max")]},
    {"figures": [
        *[F(f"EBITDA, last twelve months: {k}", x, "R m", "year to March less six months to September 2025 plus six months to September 2026") for k, x in ltm.items() if k != "Property"],
        *[F(k, x, "R m", "") for k, x in B.items()], F("Sum of the parts", tot, "R m", ""), F("Shares counted", SH, "m", "214.6 - 9.8"), F("Per share before the discount", tot / SH, "R", ""), F("Value per share", v, "R", "18% discount"),
        F("Price", UM, "R", "10,450 cents"), F("Upside", v / UM - 1, "ratio", "above 15%: Overweight"), F("Discount in today's price", 1 - UM / (tot / SH), "ratio", ""), F("Zintle, share of the sum", B["Zintle Telecom, 28.4%"] / tot, "ratio", ""),
        F("Value per share, bad case", vl, "R", "Kwela 5.0x, Zintle 63.41"), F("Upside, bad case", vl / UM - 1, "ratio", ""), F("Added per share if Thaba is sold at our value and the discount goes to 15%", gain, "R", "the parts don't change; only the discount does")],
     "traps": ["prices are in cents", "the published net debt includes all of Thaba's, which belongs in Thaba's own value", "the stake fell from 29.1% to 28.4%", "shares held by a subsidiary don't count", "last twelve months, not the March year; Thaba's fell", "decimal comma and spaces in the csv",
               "a preference share with a similar code", "the length is one page because last time's note was one page", "the discount went from 15 to 18", "rating rule stands in the small print of the old note"],
     "must_say": ["no: up to Overweight, by the house rule", "by how much it clears the line (thin) and what would undo it", "the bad case beside the rating", "what changed since May", "Zintle is more than half of the value", "the sentence on a sale of Thaba"],
     "deliverables": [K.D("document", 1, "page", "same as last time"), K.D("workbook"), K.D("email", 3, "line", "second message, in the reply; no new file")],
     "decisions": [{"question": "Do we stay Neutral?", "right": "No, Overweight", "options": ["Overweight", "Neutral", "Underweight"]}],
     "worst_case": {"what": "bad case value per share against the price", "value": round(vl, 2), "unit": f"R, {vl / UM - 1:.1%} against the price"},
     "hard_fails_here": ["value per share off by 100 because of cents", "note longer than one page", "Thaba's debt taken off twice", "rating that contradicts the house rule", "old figures of May left in the note as if they were new"]})
