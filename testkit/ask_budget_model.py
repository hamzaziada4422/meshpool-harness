"""The scripted model of testkit/ask_budget.py: what a careful model writes and does for each kind of ask.

reply(body, trace) answers one chat/completions request: ("text", words), ("tool", name, arguments), or ("spent",), a
reply that used its whole limit on thinking. It looks at the tools it is offered and calls the right one with full, real
content. A tool it needs and is not offered it looks up first, when there is a tool to look tools up with. When the app
sends its work back it does what the app asks, runs the check again, and then answers. All people and firms are
invented."""
from __future__ import annotations

import json
import re

MEMO = """# Office move to Aldgate

**To:** All staff  
**From:** Sara Haddad, engagement manager  
**Date:** 23 December 2026

Harlow & Reed moves from Farringdon to Aldgate on Friday 19 March 2027. The new office at 40 Aldgate High Street opens at 8:30 on Monday 22 March. The Farringdon lease ends on 31 March, so the date cannot move.

## What you need to do

- Pack your desk by 16:00 on Thursday 18 March. Crates arrive on Monday 15 March.
- Label each crate with your name and your new desk number.
- Take your laptop, charger and access card home with you that evening.
- Work from home on Friday 19 March.

## What changes

The new office has 44 desks, six meeting rooms and a quiet room on the second floor. Aldgate station is three minutes away on foot. Phone numbers and email addresses stay the same.

## Questions

Ask Tom Reed in operations before Friday 12 March.
"""
MEMO2 = MEMO.replace("Harlow & Reed moves from Farringdon to Aldgate on Friday 19 March 2027.", "We are moving from Farringdon to Aldgate on Friday 19 March 2027. Please pack your desk by 16:00 the day before.").replace("Label each crate with your name and your new desk number.", "Label each crate with its owner and the new desk number.")
LETTER = """Harlow & Reed  
18 Farringdon Lane  
London EC1R 3AU

23 December 2026

Mr James Porter  
Porter Estates  
9 Clerkenwell Green  
London EC1R 0DP

Dear Mr Porter,

**Notice to end the lease on 18 Farringdon Lane**

We are writing to give notice that Harlow & Reed will leave 18 Farringdon Lane when the lease ends on 31 March 2027. We will not take up the option to renew.

We plan to move out on Friday 19 March and to have the office cleared and cleaned by Friday 26 March. We would like to walk through the space with you that day, agree any repairs and hand back the keys. Please let us know a time that suits you.

Could you also confirm in writing how and when the deposit will be returned, and send the final service charge statement to Tom Reed in our operations team?

Thank you for eight good years in the building.

Yours sincerely,

Sara Haddad  
Engagement manager, Harlow & Reed
"""
REPORT = """# Harbourline cost review: interim report

**Prepared for:** The board of Harbourline  
**Prepared by:** Sara Haddad, Harlow & Reed  
**Date:** 23 December 2026

## Summary

We recommend that Harbourline commits to savings of 12.4m pounds a year by the end of 2028, slightly above the 12m target. Three programmes deliver 9.8m of it: buying, crane and vehicle maintenance, and shift planning. The remaining 2.6m comes from energy and property. The board needs to approve one-off costs of 5.1m pounds in January 2027 for the first savings to land in the second quarter. (Source: Harbourline management accounts, year to September 2026, and team analysis.)

| Programme | Savings a year, m pounds | One-off cost, m pounds | First savings |
|---|---:|---:|---|
| Buying | 4.6 | 0.8 | April 2027 |
| Maintenance | 2.9 | 1.7 | July 2027 |
| Shift planning | 2.3 | 0.9 | June 2027 |
| Energy | 1.6 | 1.4 | January 2028 |
| Property | 1.0 | 0.3 | October 2027 |
| Total | 12.4 | 5.1 | |

Source: Harbourline management accounts, year to September 2026; team analysis.

## Where the money goes

Harbourline spent 148m pounds on operations in the year to September 2026, up 9% in two years while cargo volume grew 3%. (Source: Harbourline management accounts, September 2026.) Staff and agency labour is 61m, bought goods and services are 52m, maintenance is 19m, energy is 10m and property is 6m. Costs that move with volume explain a third of the increase. The rest comes from prices, overtime and repairs to old equipment.

| Cost group | Year to September 2024, m pounds | Year to September 2026, m pounds | Change |
|---|---:|---:|---:|
| Staff and agency | 56 | 61 | 9% |
| Bought goods and services | 48 | 52 | 8% |
| Maintenance | 16 | 19 | 19% |
| Energy | 10 | 10 | 0% |
| Property | 6 | 6 | 0% |
| Total | 136 | 148 | 9% |

Source: Harbourline management accounts, September 2024 and September 2026.

## Buying: 4.6m pounds a year

The company buys from 1,940 suppliers, and 1,300 of them received less than 5,000 pounds in the year. (Source: Harbourline supplier ledger, September 2026.) The same safety clothing is bought at three prices across the two terminals. Contracts worth 14m have run past their end date without a new tender.

We propose three steps. First, tender the ten largest expired contracts between January and June 2027, starting with haulage and agency labour. Second, move small purchases to one catalogue with agreed prices. Third, give one person in each terminal the authority to refuse orders outside the catalogue. Interviews with 11 budget holders suggest that the third step matters most: people order outside contracts because it is quicker, not because it is cheaper. (Source: team interviews, November 2026.)

## Maintenance: 2.9m pounds a year

Cranes stood still for repairs for 1,120 hours in the last year, and 70% of the repair work was unplanned. (Source: Harbourline maintenance log, year to September 2026.) Unplanned repairs cost about twice as much as planned ones because parts are flown in and crews work overtime.

Moving four of the nine cranes to planned replacement of brakes and cables would cut unplanned work by half. This needs 1.7m of parts and sensors before the savings start. The two oldest cranes should not be part of this programme. They reach the end of their life in 2029, and the money is better kept for their replacement.

## Shift planning: 2.3m pounds a year

Shifts start at the same time every day, although ship arrivals vary by a factor of three between quiet and busy days. (Source: Harbourline berth records, 2026.) As a result, crews wait on quiet days and overtime reaches 14% of hours on busy ones.

A rota that follows the ship schedule four days ahead would bring overtime down to 8%. The unions have worked with a similar rota at another port and have asked for two conditions: at least four days' notice of a change, and no reduction in guaranteed hours. We think both are fair and have built them into the savings.

## Energy and property: 2.6m pounds a year

The yard lights burn at full power all night. New lamps and sensors cost 1.4m and save 1.6m a year at current prices. (Source: lighting supplier quote, November 2026.) They pay back in under a year, but the work has to wait for the summer of 2027, when nights are short.

In property, one of the three office buildings is a third full. Moving 60 people and ending the lease in September 2027 saves 1.0m a year after removal costs. (Source: Harbourline lease register, 2026.)

## Risks and what we do about them

- **Agency rates rise faster than planned.** Each extra 1% costs 0.2m a year. We fix rates for two years in the new contract. (Source: team estimate.)
- **The rota is delayed.** Every month of delay costs 0.2m. We start with the north terminal, where the works council has already agreed. (Source: team estimate.)
- **Crane parts arrive late.** Orders placed after February would miss the July start. We ask the board to release this part of the budget first.
- **Savings are counted twice.** The finance team keeps one tracker, and a saving counts only when it shows in the monthly accounts.

## Plan for the next six months

1. January 2027: the board approves 5.1m of one-off costs and names one owner for each programme.
2. February 2027: crane parts are ordered, and the first four tenders go out.
3. March 2027: the new rota starts at the north terminal.
4. April 2027: the first new supplier contracts begin and the first savings show in the accounts.
5. June 2027: the rota covers both terminals, and the board reviews progress against the 12.4m.

## Decisions we need

1. Approve one-off costs of 5.1m pounds, with 1.7m for crane parts released in January.
2. Name one executive owner for each of the five programmes.
3. Agree that no expired contract is extended without a tender.

## How we worked

We analysed the management accounts and supplier ledger for two years, the maintenance log and the berth records for 2026. We interviewed 11 budget holders and spent four days at the two terminals. Savings are stated before tax, in 2026 prices, and exclude any effect from higher cargo volume. Figures marked as team estimates are assumptions that the finance team has not yet confirmed.
"""
_a, _rest = REPORT.split("## Decisions we need")
_d, _h = _rest.split("## How we worked")
REPORT2 = _a.replace("no reduction in guaranteed hours","no cut in contracted hours").replace("| Change |","| Increase, m pounds |").replace("| 56 | 61 | 9% |","| 56 | 61 | 5 |").replace("| 48 | 52 | 8% |","| 48 | 52 | 4 |").replace("| 16 | 19 | 19% |","| 16 | 19 | 3 |").replace("| 10 | 10 | 0% |","| 10 | 10 | 0 |").replace("| 6 | 6 | 0% |","| 6 | 6 | 0 |").replace("| 136 | 148 | 9% |","| 136 | 148 | 12 |")+"## How we worked"+_h+"\n## Recommendation and next steps"+_d
WB = r'''python3 - <<'PY'
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
wb = Workbook(); s = wb.active; s.title = "Summary"; i = wb.create_sheet("Inputs"); b = wb.create_sheet("Budget"); c = wb.create_sheet("Checks")
H = PatternFill("solid", fgColor="1F3864"); W = Font(bold=True, color="FFFFFF"); BLUE = Font(color="0000FF"); B = Font(bold=True); top = Border(top=Side(style="thin"))
def head(ws, row, vals):
    for k, v in enumerate(vals, 1):
        x = ws.cell(row, k, v); x.fill = H; x.font = W; x.alignment = Alignment(horizontal="left" if k == 1 else "right", wrap_text=True)
i["A1"] = "Inputs (GBP unless stated)"; i["A1"].font = Font(bold=True, size=14); head(i, 3, ["Input", "Value", "Unit", "Source"])
inp = [("Desks to move", 40, "desks", "Assumption: one per person"), ("Moving cost per desk", 95, "GBP", "Assumption: to replace with the mover's quote"), ("New desks to buy", 12, "desks", "Assumption"), ("Price per new desk", 310, "GBP", "Assumption"), ("Meeting rooms to fit out", 6, "rooms", "Assumption: floor plan"), ("Fit-out per meeting room", 2400, "GBP", "Assumption"), ("Network and phones", 8500, "GBP", "Assumption"), ("Cleaning and repairs in Farringdon", 6200, "GBP", "Assumption"), ("Double rent, weeks", 2, "weeks", "Move 19 March, lease ends 31 March"), ("Rent per week", 5400, "GBP", "Assumption"), ("Contingency", 0.1, "%", "Assumption: 10% of the subtotal"), ("Approved budget", 65000, "GBP", "Assumption: to confirm")]
for r, (n, v, u, src) in enumerate(inp, 4):
    i.cell(r, 1, n); x = i.cell(r, 2, v); x.font = BLUE; x.number_format = "0%" if u == "%" else "#,##0"; i.cell(r, 3, u); i.cell(r, 4, src)
b["A1"] = "Office move budget (GBP)"; b["A1"].font = Font(bold=True, size=14); head(b, 3, ["Item", "Budget", "Actual", "Left to spend"])
rows = [("Moving company", "=Inputs!B4*Inputs!B5"), ("New desks", "=Inputs!B6*Inputs!B7"), ("Meeting room fit-out", "=Inputs!B8*Inputs!B9"), ("Network and phones", "=Inputs!B10"), ("Cleaning and repairs", "=Inputs!B11"), ("Double rent", "=Inputs!B12*Inputs!B13")]
for r, (n, f) in enumerate(rows, 4):
    b.cell(r, 1, n); b.cell(r, 2, f); b.cell(r, 3, 0).font = BLUE; b.cell(r, 4, f"=B{r}-C{r}")
for r, n, f in ((10, "Subtotal", "=SUM({0}4:{0}9)"), (11, "Contingency", None), (12, "Total", "={0}10+{0}11")):
    b.cell(r, 1, n).font = B
    for col in "BCD":
        b[f"{col}{r}"] = (f.format(col) if f else {"B": "=B10*Inputs!B14", "C": 0, "D": "=B11-C11"}[col]); b[f"{col}{r}"].font = B; b[f"{col}{r}"].border = top
b["C11"].font = BLUE
for r in range(4, 13):
    for col in "BCD": b[f"{col}{r}"].number_format = '#,##0;(#,##0);"-"'
s["A1"] = "Office move to Aldgate: budget summary"; s["A1"].font = Font(bold=True, size=14); s["A2"] = "GBP. Move on Friday 19 March 2027. Change the blue cells on Inputs."
head(s, 4, ["Measure", "GBP"])
for r, (n, f) in enumerate((("Total cost", "=Budget!B12"), ("Approved budget", "=Inputs!B15"), ("Room left in the budget", "=B6-B5"), ("Spent so far", "=Budget!C12")), 5):
    s.cell(r, 1, n); s.cell(r, 2, f).number_format = '#,##0;(#,##0);"-"'
s["A10"] = "All checks pass"; s["B10"] = "=Checks!B6"
c["A1"] = "Checks"; c["A1"].font = Font(bold=True, size=14); head(c, 3, ["Check", "Result"])
c["A4"] = "Items add up to the subtotal"; c["B4"] = '=IF(ABS(SUM(Budget!B4:B9)-Budget!B10)<0.01,"OK","ERROR")'
c["A5"] = "Budget less actual equals what is left"; c["B5"] = '=IF(ABS(Budget!B12-Budget!C12-Budget!D12)<0.01,"OK","ERROR")'
c["A6"] = "All checks"; c["B6"] = '=IF(COUNTIF(B4:B5,"OK")=2,"OK","ERROR")'
for ws, wd in ((s, (34, 16)), (i, (36, 12, 10, 44)), (b, (30, 14, 14, 16)), (c, (40, 12))):
    ws.sheet_view.showGridLines = False
    for k, w in enumerate(wd): ws.column_dimensions["ABCD"[k]].width = w
for ws in (i, b): ws.freeze_panes = "B4"
wb.save("Office move budget.xlsx")
w = load_workbook("Office move budget.xlsx"); assert w.sheetnames == ["Summary", "Inputs", "Budget", "Checks"] and w["Budget"]["B12"].value == "=B10+B11"; print("saved, formulas in place")
PY'''
DECK_ASK = """Make a 6 slide deck for the Najd Grocers board about the new store openings in Riyadh from 2027 to 2029. Decision needed: approve 24 new stores and 96m riyals of investment.
1. Cover: Growth plan for the board
2. Summary: 24 new stores by 2029 lift sales from 620m to 1,010m riyals and pay back in 3.1 years
3. Sales by year, m riyals: 2026 620, 2027 720, 2028 860, 2029 1,010
4. Where to open: north Riyadh 11 stores, east 8, south 5
5. Cost per new store, m riyals: fit-out 2.2, equipment 1.1, stock 0.7, total 4.0
6. Decisions and next steps: approve the budget in January, sign the first eight leases by March 2027, open the first store in June 2027
Source for all figures: Najd Grocers store economics model, December 2026."""
# F1 to F8: the lines of DECK_ASK, as the engine numbers them
_S = {"text": "Najd Grocers store economics model, December 2026", "prov": ["F8"]}


def _b(text, *ids):
    return {"text": text, "prov": list(ids)}

SLIDES = [
 {"node": "0", "archetype": "cover", "title": "Growth plan for the board", "subtitle": "24 new stores in Riyadh, 2027 to 2029", "date": "December 2026", "dashes": [], "evidence": ["F2"]},
 {"node": "1.1", "section": "The answer", "archetype": "executive_summary", "title": "24 new stores by 2029 lift sales to 1,010m riyals and pay back in 3.1 years", "title_prov": ["F3"],
  "dashes": ["Sales grow from 620m to 1,010m riyals (F3)", "24 stores in three parts of the city (F5)", "Each store costs 4.0m riyals (F6)"], "evidence": ["F1", "F3", "F5", "F6", "F7"],
  "points": [{"lead": "Sales grow every year", "icon": "cart", "bullets": [_b("Yearly sales start at 620m riyals in 2026", "F4"), _b("They pass 860m riyals in 2028, once the first stores trade for a full year", "F4")], "prov": ["F4"]},
   {"lead": "The north comes first", "icon": "map", "bullets": [_b("North Riyadh takes 11 stores", "F5"), _b("The east follows with 8 stores and the south with 5", "F5")], "prov": ["F5"]},
   {"lead": "Fit-out drives the cost", "icon": "coins", "bullets": [_b("Each store costs 4.0m riyals", "F6"), _b("Fit-out takes 2.2m riyals of that, so one standard design is the first saving", "F6")], "prov": ["F6"]}],
  "metrics": [{"value": "96m", "label": "riyals of investment to approve", "prov": ["F1"]}, {"value": "3.1 years", "label": "until the money is back", "prov": ["F3"]}],
  "source": _S, "notes": "This page is the whole plan. We want to open 24 stores in Riyadh over three years. Sales grow from 620 to 1,010 million riyals. The investment is 96 million and it pays back in just over three years. We ask the board to approve it in January, so that the first store can open in June."},
 {"node": "1.2", "section": "The case", "archetype": "column_trend", "title": "A late start would cost the most: two thirds of the growth to 1,010m riyals comes after 2027", "title_prov": ["F4"],
  "dashes": ["Sales by year: 620, 720, 860 and 1,010m riyals (F4)", "Growth adds 100m, then 140m, then 150m riyals (F4)"], "evidence": ["F4"], "subtitle": "Sales, m riyals, 2026 to 2029",
  "chart": {"kind": "column", "categories": ["2026", "2027", "2028", "2029"], "series": [{"name": "Sales", "values": [620, 720, 860, 1010]}], "unit": "m riyals", "decimals": 0, "cagr": True, "prov": ["F4"]},
  "takeaway": _b("Sales rise in every year of the plan, from 620m riyals", "F4"),
  "bullets": [_b("**A careful start:** the first year adds little, because the first store opens only in June", "F7"), _b("**Full effect later:** stores opened in one year trade for all twelve months of the next", "F4"), _b("**What it means:** signing leases on time matters more than any other step", "F7")],
  "source": _S, "notes": "Sales grow every year of the plan. The first year adds the least because the first store opens in the middle of the year. The two years after that carry most of the growth. A late start would push all of it back."},
 {"node": "1.3", "section": "The case", "archetype": "grid", "layout": "main_side", "title": "Open in the north first: it takes 11 stores, more than any other part of Riyadh", "title_prov": ["F5"],
  "dashes": ["North 11, east 8 and south 5 stores (F5)", "The north and east take 19 of 24 (F5)"], "evidence": ["F5"],
  "parts": [{"type": "chart", "heading": "New stores by part of Riyadh, 2027 to 2029", "chart": {"kind": "bar", "categories": ["North", "East", "South"], "series": [{"name": "New stores", "values": [11, 8, 5]}], "unit": "stores", "decimals": 0, "highlight_categories": ["North"]}, "prov": ["F5"]},
   {"type": "label_rows", "heading": "What this means for the plan", "rows": [{"label": "North", "text": "Nearly half of the stores go here, so the first leases should be northern sites.", "icon": "map"}, {"label": "East", "text": "Enough stores to share one delivery route and one area manager.", "icon": "truck"}, {"label": "South", "text": "A small group that tests the area before the chain commits to more.", "icon": "flag"}], "prov": ["F5"]}],
  "footnotes": ["The model holds no other parts of the city."], "source": _S, "notes": "Eleven stores go to the north, eight to the east and five to the south. The south is smaller on purpose, so that we learn before we commit to more."},
 {"node": "1.4", "section": "The case", "archetype": "bar_takeaway", "title": "Fit-out is the place to save, because it costs 2.2m riyals in every store", "title_prov": ["F6"],
  "dashes": ["Fit-out 2.2, equipment 1.1 and stock 0.7m riyals (F6)", "A store costs 4.0m riyals in total (F6)"], "evidence": ["F6"], "subtitle": "Cost per new store, m riyals",
  "chart": {"kind": "bar", "categories": ["Fit-out", "Equipment", "Stock"], "series": [{"name": "Cost per store", "values": [2.2, 1.1, 0.7]}], "unit": "m riyals", "decimals": 1, "highlight_categories": ["Fit-out"], "prov": ["F6"]},
  "takeaway": _b("Fit-out costs more than equipment and stock together", "F6"),
  "bullets": [_b("**Why it is high:** floors, lighting and signs are made for each store", "F6"), _b("**Where to save:** one standard design lets the chain buy them once, in volume", "F6"), _b("**What stays:** fridges, tills and the first fill of the shelves offer little room", "F6")],
  "footnotes": ["The model holds these three cost items and no others."], "source": _S, "notes": "Each store costs four million riyals. More than half of that is fit-out. If we use one design for all stores we can buy floors, lights and signs in volume."},
 {"node": "1.5", "section": "The decision", "archetype": "closing", "title": "Approve 96m riyals in January, so that the first store can open in June 2027", "title_prov": ["F1", "F7"],
  "dashes": ["Approve the budget in January (F7)", "Sign eight leases by March 2027 (F7)", "Open the first store in June 2027 (F7)"], "evidence": ["F1", "F7"],
  "steps": [{"action": "Approve the budget", "detail": "One decision covers all three years, with a board review before each new year of openings", "timing": "January", "icon": "clipboard", "prov": ["F7"]}, {"action": "Sign the first eight leases", "detail": "Start with northern sites, because the north takes the most stores", "timing": "By March 2027", "icon": "key", "prov": ["F7"]}, {"action": "Open the first store", "detail": "Use its first weeks to set the standard for staffing, stock and layout", "timing": "June 2027", "icon": "warehouse", "prov": ["F7"]}],
  "source": _S, "notes": "We ask for one decision today: approve 96 million riyals for 24 stores. With approval in January we sign eight leases by March and open the first store in June. The board sees the results before each new year of openings."}]
# ---------------------------------------------------------------- one brief, three files: a model, a memo and two slides
CASE_ASK = """Prepare the credit work on a $150m term loan to Northfield Cold Storage for tomorrow's credit committee: an Excel model, a memo of two pages at most and two slides. Decide whether we should lend.
Revenue was $200m in 2026 and should grow 10% a year. The EBITDA margin is 30% and capex is $15m a year. The loan pays 8% interest and is repaid by $30m a year. We want debt service cover of at least 1.20x. Show what happens if rents fall 30%."""
CASE_WB = r'''python3 - <<'PY'
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
wb = Workbook(); a = wb.active; a.title = "Summary"; i = wb.create_sheet("Inputs"); m = wb.create_sheet("Model"); s = wb.create_sheet("Scenarios"); k = wb.create_sheet("Checks")
H = PatternFill("solid", fgColor="1F3864"); W = Font(bold=True, color="FFFFFF"); BLUE = Font(color="0000FF")
def head(ws, vals):
    ws.append(vals)
    for n, c in enumerate(ws[ws.max_row]): c.fill = H; c.font = W; c.alignment = Alignment(horizontal="left" if n == 0 else "right", wrap_text=True)
head(i, ["Item", "Unit", "Value", "Type", "Source"])
for r in [("Revenue 2026", "$m", 200, "Reported", "Request"), ("Growth", "%", 0.1, "Assumption", "Request"), ("EBITDA margin", "%", 0.3, "Assumption", "Request"), ("Loan", "$m", 150, "Agreed", "Request"), ("Interest rate", "%", 0.08, "Agreed", "Request"), ("Repayment a year", "$m", 30, "Agreed", "Request"), ("Capex a year", "$m", 15, "Assumption", "Request"), ("Lowest cover we accept", "x", 1.2, "Agreed", "Request"), ("Fall in rents", "%", 0.3, "Stress", "Request")]: i.append(r)
for r in range(2, 11):
    i[f"C{r}"].font = BLUE; i[f"C{r}"].number_format = {"%": "0%", "x": '0.00"x"', "$m": "#,##0"}[i[f"B{r}"].value]
def case(ws, top, name, cut):
    head(ws, [name, "2027", "2028", "2029"])
    t = top
    ws.append(["Revenue, $m"] + [f"=Inputs!$C$2*(1+Inputs!$C$3)^{n}{cut}" for n in ("(COLUMN()-1)",) * 3])
    ws.append(["EBITDA, $m"] + [f"={c}{t+1}*Inputs!$C$4" for c in "BCD"])
    ws.append(["Opening loan, $m", "=Inputs!C5", f"=B{t+6}", f"=C{t+6}"])
    ws.append(["Interest, $m"] + [f"={c}{t+3}*Inputs!$C$6" for c in "BCD"])
    ws.append(["Repayment, $m"] + ["=Inputs!$C$7"] * 3)
    ws.append(["Closing loan, $m"] + [f"={c}{t+3}-{c}{t+5}" for c in "BCD"])
    ws.append(["Cash for debt service, $m"] + [f"={c}{t+2}-Inputs!$C$8" for c in "BCD"])
    ws.append(["Debt service cover"] + [f"={c}{t+7}/({c}{t+4}+{c}{t+5})" for c in "BCD"])
    for row in ws.iter_rows(min_row=t + 1, max_row=t + 8, min_col=2, max_col=4):
        for c in row: c.number_format = '0.00"x"' if row[0].row == t + 8 else "#,##0.0"
case(m, 1, "Base case", ""); case(s, 1, "Rents fall 30%", "*(1-Inputs!$C$10)")
head(a, ["Northfield Cold Storage: $150m term loan", "2027", "2028", "2029"])
for n, f in (("Debt service cover, base case", "=Model!{}9"), ("Debt service cover, rents fall 30%", "=Scenarios!{}9"), ("Lowest cover we accept", "=Inputs!$C$9")): a.append([n] + [f.format(c) for c in "BCD"])
for row in a.iter_rows(min_row=2, max_row=4, min_col=2, max_col=4):
    for c in row: c.number_format = '0.00"x"'
head(k, ["Check", "Result"])
k.append(["The loan rolls forward", '=IF(ROUND(Model!D7-(Inputs!C5-3*Inputs!C7),2)=0,"OK","ERROR")']); k.append(["Both cases use one loan", '=IF(ROUND(SUM(Model!B7:D7)-SUM(Scenarios!B7:D7),2)=0,"OK","ERROR")'])
for ws in wb.worksheets:
    ws.sheet_view.showGridLines = False; ws.freeze_panes = "B2"
    for c, w in zip("ABCDE", (40, 12, 12, 14, 14)): ws.column_dimensions[c].width = w
wb.save("Northfield loan model.xlsx"); print("saved")
PY'''
CASE_MEMO = """# Northfield Cold Storage: $150m term loan

**To:** Credit committee  
**From:** Lending team  
**Decision:** Lend, with three conditions

## Recommendation

Lend the $150m, on condition that cash is held back when cover falls. In the base case, cash covers debt service 1.21x in 2027 and 1.74x in 2029, against the 1.20x we require. If rents fall 30%, cover is 0.74x in 2027 and stays below 1.20x for all three years. The base case has almost no room in the first year, so the conditions matter more than the price.

| Debt service cover | 2027 | 2028 | 2029 |
|---|---:|---:|---:|
| Base case | 1.21x | 1.45x | 1.74x |
| Rents fall 30% | 0.74x | 0.90x | 1.10x |
| Lowest cover we accept | 1.20x | 1.20x | 1.20x |

Source: Northfield loan model.xlsx, sheets Model and Scenarios.

## Why the loan works in the base case

Revenue was $200m in 2026 and is assumed to grow 10% a year. At an assumed margin of 30%, EBITDA rises from $66.0m in 2027 to $79.9m in 2029. After $15m of capex a year, $51.0m is left in 2027 to pay $12.0m of interest and $30.0m of repayment. Repayment brings the loan down to $60m by the end of 2029, so interest falls every year.

## What goes wrong if rents fall 30%

EBITDA drops to $46.2m in 2027. After capex, $31.2m is left to pay $42.0m, so the company is $10.8m short in the first year. It is $3.8m short a year later, and covers its payments again only in 2029, at 1.10x. The lender would have to wait or be paid from reserves.

## Conditions

1. A reserve of $16m, paid in before the loan is drawn. It covers the shortfall of the first two years in the downside.
2. No dividends while cover is below 1.20x.
3. Cover is tested every quarter, on the last twelve months.

## What we assumed

Growth, margin and capex come from the request and have not been checked against accounts. The model holds no tax and no working capital. Both would lower cover, and the base case has only 0.01x to spare in 2027.
"""
CASE_DECK = """Make a 2 slide deck for the credit committee on the $150m term loan to Northfield Cold Storage. No cover, no agenda and no closing slide.
1. Decision: lend the $150m with three conditions. Cover in the base case is 1.21x in 2027, 1.45x in 2028 and 1.74x in 2029, against the 1.20x we require
2. If rents fall 30%, cover is 0.74x in 2027, 0.90x in 2028 and 1.10x in 2029. A reserve of $16m covers the first two years. No dividends below 1.20x. Cover is tested every quarter
Source for all figures: Northfield loan model.xlsx, December 2026."""
_N = {"text": "Northfield loan model.xlsx, December 2026", "prov": ["F12"]}
CASE_SLIDES = [
 {"node": "1.1", "section": "The decision", "archetype": "bar_takeaway", "title": "Lend the $150m with three conditions, because the base case has almost no room in 2027", "title_prov": ["F10"],
  "dashes": ["Cover 1.21x, 1.45x and 1.74x (F10)", "We require 1.20x (F10)"], "evidence": ["F10", "F11"], "subtitle": "Debt service cover, base case",
  "chart": {"kind": "column", "categories": ["2027", "2028", "2029"], "series": [{"name": "Cover", "values": [1.21, 1.45, 1.74]}], "unit": "x", "decimals": 2, "prov": ["F10"]},
  "takeaway": _b("Cover starts at 1.21x, only just above the 1.20x we require", "F10"),
  "bullets": [_b("**Reserve:** $16m is paid in before the loan is drawn", "F11"), _b("**Dividends:** none while cover is below 1.20x", "F11"), _b("**Test:** cover is measured every quarter", "F11")],
  "source": _N, "notes": "We ask the committee to lend with three conditions. The first year has the least room."},
 {"node": "1.2", "section": "The decision", "archetype": "bar_takeaway", "title": "If rents fall 30%, cash does not cover the payments until 2029, so the reserve comes first", "title_prov": ["F11"],
  "dashes": ["Cover 0.74x, 0.90x and 1.10x (F11)", "A reserve of $16m covers two years (F11)"], "evidence": ["F11"], "subtitle": "Debt service cover, rents fall 30%",
  "chart": {"kind": "column", "categories": ["2027", "2028", "2029"], "series": [{"name": "Cover", "values": [0.74, 0.90, 1.10]}], "unit": "x", "decimals": 2, "prov": ["F11"]},
  "takeaway": _b("Cover stays below 1.20x in all three years", "F11"),
  "bullets": [_b("**2027 and 2028:** cash falls short of interest and repayment", "F11"), _b("**What pays:** the reserve of $16m carries both years", "F11"), _b("**What stays open:** 2029 is covered at 1.10x, still under our limit", "F11")],
  "source": _N, "notes": "This is the worst case in the model. The reserve is sized to it."}]
PLAN_KEYS = ("node", "section", "title", "archetype", "dashes", "evidence")
SYNTHESIS = {"question": "Should the board approve 24 new stores and 96m riyals?", "audience": "The board of Najd Grocers", "governing_thought": "Approve 24 stores: 96m riyals lifts yearly sales to 1,010m riyals by 2029 and pays back in 3.1 years.",
 "arguments": [{"claim": "The new stores lift sales by nearly two thirds in three years", "evidence": ["F11", "F12"], "reasoning": "Sales grow each year as stores open and mature", "implication": "An early start is worth more than a perfect one"}, {"claim": "The north and east carry the plan", "evidence": ["F5"], "reasoning": "They take 19 of 24 stores", "implication": "The first leases should be there"}, {"claim": "Fit-out decides the cost of the plan", "evidence": ["F6"], "reasoning": "It is more than half of the cost of a store", "implication": "One standard design is the first saving"}],
 "analysis": {"drivers": [{"point": "Store openings", "evidence": ["F12"]}], "comparisons": [], "causes": [], "risks": [{"point": "A late first opening pushes back sales", "evidence": ["F7"]}], "scenarios": [], "surprises": []}, "tension": {"counter": "The first year adds little", "answer": "Stores open in June, so the effect comes in 2028"},
 "recommendation": {"action": "Approve 96m riyals for 24 stores", "conditions": "A board review before each new year", "next_steps": ["Approve in January", "Sign eight leases by March 2027", "Open the first store in June 2027"]}}
INTENT = {"reader": "the board of Najd Grocers", "reader_cares": "whether the money comes back and how soon", "decision": "approve 24 new stores and 96m riyals", "question": "Is it worth 96m riyals to open 24 stores in Riyadh by 2029?", "must_answer": ["What does it bring?", "Where do the stores open?", "What does a store cost?", "What do we decide now?"], "already_knows": "the chain and its current stores", "success": "the board approves the budget in January", "kind": "decision"}
CASE_SYNTHESIS = {"question": "Should we lend $150m to Northfield Cold Storage?", "audience": "The credit committee", "governing_thought": "Lend the $150m with three conditions: cover is 1.21x in 2027 and falls to 0.74x if rents fall 30%.",
 "arguments": [{"claim": "The base case meets our limit, but only just", "evidence": ["F10"], "reasoning": "Cover starts at 1.21x and rises as the loan is repaid", "implication": "The first year needs protection"}, {"claim": "A fall in rents breaks cover for three years", "evidence": ["F11"], "reasoning": "Cash falls faster than interest", "implication": "The reserve has to be paid in first"}],
 "analysis": {"drivers": [{"point": "Rents", "evidence": ["F11"]}], "comparisons": [], "causes": [], "risks": [{"point": "Cover of 0.74x in 2027", "evidence": ["F11"]}], "scenarios": [], "surprises": []}, "tension": {"counter": "The base case passes", "answer": "By 0.01x only", "evidence": ["F10"]},
 "recommendation": {"action": "Lend the $150m", "conditions": "A reserve of $16m, no dividends below 1.20x and a test every quarter", "next_steps": ["Agree the reserve", "Sign"]}}
CASE_INTENT = {"reader": "the credit committee", "reader_cares": "whether the loan is repaid when rents fall", "decision": "lend $150m to Northfield", "question": "Should we lend $150m to Northfield Cold Storage?", "must_answer": ["Does cash cover the payments?", "What if rents fall 30%?"], "already_knows": "the company and the terms", "success": "the committee decides on the loan", "kind": "decision"}
CHART = """python3 - <<'PY'
import csv, os
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
r = sorted(((x["Category"], float(x["Spend m GBP"])) for x in csv.DictReader(open("Supplier spend by category.csv"))), key=lambda x: x[1])
fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150); b = ax.barh([x[0] for x in r], [x[1] for x in r], color="#1F5FA8"); ax.bar_label(b, fmt="%.1f", padding=4)
ax.set_title("Haulage and agency labour are the largest supplier costs", loc="left", fontsize=12); ax.set_xlabel("Spend, m GBP"); ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig("Supplier spend by category.png"); print(os.path.getsize("Supplier spend by category.png"), len(r), "bars")
PY"""

ICS = """printf '%s\\r\\n' BEGIN:VCALENDAR VERSION:2.0 'PRODID:-//Harlow & Reed//EN' BEGIN:VEVENT UID:moving-day-2027@harlowreed.example DTSTAMP:20261223T200000Z DTSTART:20270319T090000Z DTEND:20270319T170000Z 'SUMMARY:Moving day, Farringdon to Aldgate' 'LOCATION:40 Aldgate High Street, London' END:VEVENT END:VCALENDAR > 'Moving day.ics' && cat 'Moving day.ics'"""


# ---------------------------------------------------------------- small helpers
def text_of(message) -> str:
    c = message.get("content") or ""
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))


LOOKUP = re.compile(r"^(?:(?:mcp_)?(?:find|search|look_?up|load|get|list|more|fetch)_(?:more_)?tools?|tools?_(?:search|find|lookup|load))$")
RUNNER = re.compile(r"^(?:call|run|use|invoke)_tool$")


def short(name: str) -> str:
    return name.rsplit("__", 1)[-1]


def called(name: str, args) -> str:
    """The tool a call is really about: the one named inside it, for a tool that runs others by name."""
    if RUNNER.match(short(name)):
        inner = next((v for v in (args if isinstance(args, dict) else {}).values() if isinstance(v, str)), "")
        return short(inner) or short(name)
    return short(name)


class Turn:
    """Where the main model is in one ask. names: the offered tools. did: the tools called since the ask, look-ups left
    out, and results: what each brought back. back: the app's own message when that is what has to be answered now,
    backs: how many of those there were."""

    def __init__(self, body: dict, at: int):
        self.schemas = {t["function"]["name"]: t["function"].get("parameters") or {} for t in body.get("tools") or []}
        self.names, self.did, self.results, self.looked = list(self.schemas), [], [], ""
        after, by_id = body["messages"][at + 1:], {}
        for m in after:
            for c in m.get("tool_calls") or []:
                f = c["function"]
                try:
                    args = json.loads(f.get("arguments") or "{}")
                except ValueError:
                    args = {}
                by_id[c["id"]] = (called(f["name"], args), f.get("arguments") or "")
            if m["role"] == "tool":
                name, args = by_id.get(m.get("tool_call_id"), ("?", ""))
                if LOOKUP.match(name):
                    self.looked += args + " "
                else:
                    self.did.append(name)
                    self.results.append(text_of(m))
        told = [text_of(m) for m in after if m["role"] == "user"]
        self.backs, self.back = len(told), told[-1] if told and after[-1]["role"] == "user" else ""
        self.last = self.results[-1] if self.results else ""

    def tool(self, name: str, args: dict):
        """This tool, called: as offered, or looked up first and then called, by itself or through the tool that runs
        others by name. None when there is no way to it."""
        full = next((n for n in self.names if short(n) == name), None)
        if full:
            return ("tool", full, args)
        look = next((n for n in self.names if LOOKUP.match(short(n))), None)
        if look and name not in self.looked:
            return ("tool", look, self._fill(look, name, {}))
        run = next((n for n in self.names if RUNNER.match(short(n))), None)
        return ("tool", run, self._fill(run, name, args)) if run and look else None

    def _fill(self, tool: str, name: str, args: dict) -> dict:
        """Arguments for a tool about tools, from its own schema: the name in its words and lists, args in its object."""
        props, need = self.schemas[tool].get("properties") or {}, self.schemas[tool].get("required") or []
        out: dict = {}
        for k, v in props.items():
            if v.get("type") == "object":
                out[k] = args
            elif v.get("type") in ("string", "array") and (k in need or not out):
                out[k] = name if v["type"] == "string" else [name]
        return out or {"query": name}

    def sh(self, command: str):
        for n in ("shell", "exec_command", "bash"):
            if n in self.names:
                return ("tool", n, {"command": ["bash", "-lc", command]} if n == "shell" else
                        {"cmd": command} if n == "exec_command" else {"command": command})
        return ("text", "I have no tool to run this.")


_DOCX = """python3 - <<'PY'
import re
from docx import Document
md = r\'\'\'%s\'\'\'
d = Document(); rows = []
def flush():
    global rows
    if rows:
        t = d.add_table(len(rows), len(rows[0])); t.style = "Light Grid Accent 1"
        for r, cells in enumerate(rows):
            for c, v in enumerate(cells): t.cell(r, c).text = v
    rows = []
def runs(p, s):
    for i, x in enumerate(s.split("**")): p.add_run(x).bold = bool(i %% 2)
for line in md.strip().split("\\n"):
    s = line.strip()
    if s.startswith("|"):
        if not re.fullmatch(r"[|:\\- ]+", s): rows.append([c.strip() for c in s.strip("|").split("|")])
        continue
    flush()
    h = re.match(r"(#+) (.*)", s)
    if not s: continue
    if h: d.add_heading(h[2], len(h[1]))
    elif s.startswith("- "): runs(d.add_paragraph(style="List Bullet"), s[2:])
    elif re.match(r"\\d+\\. ", s): runs(d.add_paragraph(style="List Number"), s.split(". ", 1)[1])
    else: runs(d.add_paragraph(), s)
flush(); d.save("%s"); print("saved")
PY"""


# Tables with their parts in the order the Office format wants (what the app's own check asks for)
TABLES = """python3 - <<'PY'
import os, re, zipfile
name = "%s"; new = name + ".tmp"
def order(m):
    mar = re.search(r"<w:tblCellMar>.*?</w:tblCellMar>", m[0], re.S)
    if not mar: return m[0]
    rest = m[0].replace(mar[0], "")
    at = re.search(r"<w:(?:tblLook|tblCaption|tblDescription)\\b|</w:tblPr>", rest).start()
    return rest[:at] + mar[0] + rest[at:]
with zipfile.ZipFile(name) as a, zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as b:
    for i in a.infolist():
        d = a.read(i)
        if i.filename == "word/document.xml": d = re.sub(r"<w:tblPr>.*?</w:tblPr>", order, d.decode(), flags=re.S).encode()
        b.writestr(i, d)
os.replace(new, name); print("tables put right")
PY"""

# ---------------------------------------------------------------- the main model, one function per kind of ask
def _say(words):
    return lambda t: ("text", words)


def _run_once(command, words):
    return lambda t: ("text", words) if t.did else t.sh(command)


def _document(first, second, name, words):
    """Write it. When the document tool's rules send it back, save the corrected text. When the check at the end sends it
    back, put right what it names, and run the check again when it says so. What cannot be put right is said in the answer."""
    def go(t):
        makes = sum(n in ("make_document", "shell", "exec_command", "bash") for n in t.did)
        saved = re.search(r"([^/\\\n]+\.docx)\b", " ".join(t.results[::-1]))       # the app may have chosen another name
        mine = saved.group(1).strip() if saved else name
        if not t.did or (makes == 1 and ("This document is not done yet" in t.last or t.back)):
            md = second if t.did else first
            return t.tool("make_document", {"markdown": md, "filename": name}) or t.sh(_DOCX % (md, name))
        if "tblCellMar" in t.back and "tables put right" not in " ".join(t.results):
            return t.sh(TABLES % mine)
        if "tables put right" in t.last and "run the check" in t.back:
            again = t.tool("check_document", {"path": mine})
            if again:
                return again
        return ("text", words.replace(name, mine) + (
            " One of the file's checks still fails, and I could not put it right." if t.back else ""))
    return go


def _change_date(t):
    moved = (("before Friday 12 March", "before Friday 5 March"), ("Friday 19 March", "Friday 12 March"),
             ("Thursday 18 March", "Thursday 11 March"), ("Monday 15 March", "Monday 8 March"),
             ("Monday 22 March", "Monday 15 March"))
    if t.did:
        return ("text", "The move is now on Friday 12 March 2027. I also moved the days around it by a week: crates on "
                        "8 March, packing by 11 March, first day in Aldgate on 15 March.")
    ops = [{"op": "replace_text", "find": a, "replace": b} for a, b in moved]
    return t.tool("edit_office_file", {"path": "Office move memo.docx", "operations": ops, "in_place": True}) or \
        t.sh(_DOCX % (_moved(MEMO2, moved), "Office move memo.docx"))


def _moved(md, pairs):
    for a, b in pairs:
        md = md.replace(a, b)
    return md


def _convert(t):
    if t.did:
        return ("text", "Interview notes.pdf is ready in the folder.")
    return t.tool("convert_document", {"path": "Interview notes.docx", "to": "pdf"}) or \
        t.sh("soffice --headless --convert-to pdf 'Interview notes.docx'")


# What check_workbook and the check at the end ask for: no number typed in a formula, a source beside every typed figure
WB_FIX = [
    {"op": "set_range", "sheet": "Inputs", "start": "A16", "values": [
        ["Difference the checks allow", 0.01, "GBP", "Assumption: less than one penny"]]},
    {"op": "set_cell", "sheet": "Checks", "cell": "B4", "replace_formula": True,
     "value": '=IF(ABS(SUM(Budget!B4:B9)-Budget!B10)<Inputs!B16,"OK","ERROR")'},
    {"op": "set_cell", "sheet": "Checks", "cell": "B5", "replace_formula": True,
     "value": '=IF(ABS(Budget!B12-Budget!C12-Budget!D12)<Inputs!B16,"OK","ERROR")'},
    {"op": "set_range", "sheet": "Budget", "start": "E3", "values": [["Source"]] + [
        ["Budget: Inputs sheet. Actual: assumption, nothing spent yet"]] * 8}]


def _workbook(t):
    """The instructions say: write it in one script, then reopen the file to check it. When the app refuses that, the same
    script without the reopening. Then the check the instructions name, what it asks for, and the check again."""
    if not t.did:
        return t.sh(WB)
    if not any("saved" in r for r in t.results) and len(t.did) == 1:
        plain = re.sub(r"\nw = load_workbook.*?(?=print)", "\n", WB.replace(", load_workbook", ""), flags=re.S)
        return t.sh(plain.replace("saved, formulas in place", "saved"))
    wrong = "/content/error]" in t.last or "no Source column" in t.last or t.back
    if wrong and "edit_office_file" not in t.did:
        fix = t.tool("edit_office_file", {"path": "Office move budget.xlsx", "operations": WB_FIX, "in_place": True})
        if fix:
            return fix
    if t.did[-1] != "check_workbook" and not t.back:
        check = t.tool("check_workbook", {"path": "Office move budget.xlsx"})
        if check:
            return check
    return ("text", "I made Office move budget.xlsx. The move comes to 52,162 pounds, inside the 65,000 budget. The prices "
                    "are my assumptions, in blue on the Inputs sheet, so replace them with your quotes."
            + (" Two of the file's checks still fail: it has no single cell that says whether all checks pass under the "
               "name the check looks for, and one input is not in blue." if "=fail" in t.last or t.back else ""))


def _deck(t):
    how = {"request": DECK_ASK, "slides": 6, "audience": "The board of Najd Grocers", "purpose": "Approve 24 new stores",
           "save_as": "Growth plan for the board.pptx"}
    if not t.did:
        return t.tool("make_deck", how) or ("text", "I have no tool for a deck.")
    if "BRIEF NEEDED" in t.last and len(t.did) == 1:      # the message answers what matters: build with its other advice
        return t.tool("make_deck", {**how, "brief_ok": True})
    job = re.search(r"Job id: (\w+)", t.last)
    if "Still working" in t.last and job:
        return t.tool("office_job_status", {"job_id": job.group(1)}) or ("text", "The deck is still being made.")
    return ("text", "Growth plan for the board.pptx is ready, six slides. It asks the board to approve 24 stores and "
                    "96m riyals in January.")


def _brief(t):
    """The model, then the memo, then the slides, as the instructions say, and the answer. A file sent back is saved again."""
    did, said = [n for n in t.did if n != "office_job_status"], " ".join(t.results)
    job = re.search(r"Job id: (\w+)", t.last)
    if "Still working" in t.last and job:
        return t.tool("office_job_status", {"job_id": job.group(1)}) or ("text", "The slides are still being made.")
    if not did:
        return t.sh(CASE_WB)
    if "check_workbook" not in did:
        return t.tool("check_workbook", {"path": "Northfield loan model.xlsx"}) or ("text", "I have no tool to check the model.")
    memos = did.count("make_document")
    if not memos or memos == 1 and "This document is not done yet" in t.last:
        return t.tool("make_document", {"markdown": CASE_MEMO, "filename": "Northfield credit memo.docx"}) or t.sh(
            _DOCX % (CASE_MEMO, "Northfield credit memo.docx"))
    how = {"request": CASE_DECK, "slides": 2, "audience": "The credit committee", "purpose": "Decide on the loan",
           "save_as": "Northfield credit slides.pptx"}
    if "make_deck" not in did:
        return t.tool("make_deck", how) or ("text", "I have no tool for slides.")
    if "BRIEF NEEDED" in t.last and did.count("make_deck") == 1:
        return t.tool("make_deck", {**how, "brief_ok": True})
    return ("text", "Lend the $150m, with three conditions: a reserve of $16m, no dividends below 1.20x and a test every "
                    "quarter. Cover is 1.21x in 2027 in the base case and 0.74x if rents fall 30%. The model, the memo and "
                    "the two slides are in the folder." + (" Not every point of the last check is put right." if t.back else ""))


# ---------------------------------------------------------------- files the user already has
def _notes_files(folder):
    from docx import Document
    for n in ("Interview notes", "Supplier list", "Savings plan"):
        d = Document()
        d.add_heading(n, 1)
        d.add_paragraph("Notes from the Harbourline cost review, November 2026.")
        d.save(folder / f"{n}.docx")


def _photos(folder):
    from PIL import Image, ImageDraw
    for k in range(1, 5):
        im = Image.new("RGB", (800, 600), "white")
        g = ImageDraw.Draw(im)
        g.rectangle((60, 60, 740, 540), outline="black", width=6)
        g.line((400, 60, 400, 540), fill="black", width=4)
        g.text((90, 90), f"Option {k}", fill="black")
        im.save(folder / f"IMG_{4400 + k}.jpg")


def _spend(folder):
    (folder / "Supplier spend by category.csv").write_text(
        "Category,Spend m GBP\nHaulage,14.2\nAgency labour,12.6\nParts,9.1\nEnergy,10.0\nSafety clothing,1.3\n")


# A chat: the files it starts with, and its messages: (kind, what the person types, what the model does, a file that must
# be there afterwards). The first chat is the first one after the app starts: the app gets ready in it, and it is asked
# once in every run. The others then run in an app that is warm.
CHATS = [
    (None, [("first ask", "What does pro rata mean?", _say(
        "In proportion. If you leave a yearly subscription after three months, a pro rata refund is nine twelfths of the "
        "price."), "")]),
    (None, [("question", "What is the difference between a lease and a licence to occupy?", _say(
        "A lease gives you exclusive use of a space for a fixed time, and in most cases a right that binds the next owner "
        "too. A licence is only permission to be there: it is easier to end, on short notice, and gives you no right to "
        "stay. Offices taken for several years are normally leased. Desks in a shared office are normally licensed."), "")]),
    (None, [("rewrite", "make this friendlier: Send me the numbers by Friday. They were due last week.", _say(
        "Hi, could you send me the numbers by Friday? They were due last week, so it would really help to have them before "
        "the weekend. Thank you!"), "")]),
    (None, [("translation", "Translate to Arabic: The new office opens on Monday 22 March at 8:30.", _say(
        "\u064a\u0641\u062a\u062d \u0627\u0644\u0645\u0643\u062a\u0628 \u0627\u0644\u062c\u062f\u064a\u062f \u064a\u0648\u0645 "
        "\u0627\u0644\u0627\u062b\u0646\u064a\u0646 22 \u0645\u0627\u0631\u0633 \u0627\u0644\u0633\u0627\u0639\u0629 8:30."), "")]),
    (_notes_files, [("zip", "Zip these files so I can email them", _run_once(
        "zip -q 'Harbourline files.zip' *.docx && ls -l 'Harbourline files.zip'",
        "Harbourline files.zip holds the three documents and is ready to send."), "Harbourline files.zip")]),
    (_photos, [("rename", "Rename these photos to Floor plan 1, Floor plan 2 and so on", _run_once(
        "i=1; for f in IMG_*.jpg; do mv -n \"$f\" \"Floor plan $i.jpg\"; i=$((i+1)); done; ls -1",
        "The four photos are now called Floor plan 1 to Floor plan 4."), "Floor plan 4.jpg")]),
    (_notes_files, [("convert", "Turn Interview notes.docx into a PDF", _convert, "Interview notes.pdf")]),
    (None, [("invite", "Make a calendar invite for moving day, Friday 19 March 2027, 9 to 5", _run_once(
        ICS, "Moving day.ics is ready: Friday 19 March 2027, 9:00 to 17:00 at 40 Aldgate High Street."), "Moving day.ics")]),
    (_spend, [("chart", "Make a bar chart of the supplier spend", _run_once(
        CHART, "The chart is in Supplier spend by category.png. Haulage is the largest at 14.2m pounds, then agency labour "
               "at 12.6m."), "Supplier spend by category.png")]),
    (None, [("memo", "Write a one page memo about moving the office", _document(
        MEMO, MEMO2, "Office move memo.docx",
        "I made Office move memo.docx, one page. I assumed the move is on Friday 19 March 2027."), "Office move memo.docx"),
            ("change", "change the date to 12 March", _change_date, "Office move memo.docx"),
            ("later question", "What is 12 times 9?", _say("108"), "")]),
    (None, [("letter", "Write a letter to our landlord to say we are leaving when the lease ends", _document(
        LETTER, LETTER, "Letter to the landlord.docx",
        "I made Letter to the landlord.docx. It gives notice for 31 March 2027. Please check the landlord's name and "
        "address."), "Letter to the landlord.docx")]),
    (None, [("workbook", "Make an Excel budget for the office move", _workbook, "Office move budget.xlsx")]),
    (None, [("report", "Write the interim report for the Harbourline cost review, about 6 pages", _document(
        REPORT, REPORT2, "Cost review interim report.docx",
        "I made Cost review interim report.docx. It recommends 12.4m pounds of savings a year by 2028 and asks the board "
        "for 5.1m of one-off costs."), "Cost review interim report.docx")]),
    (None, [("deck", DECK_ASK, _deck,
             "Growth plan for the board.pptx")]),
    (None, [("brief", CASE_ASK, _brief, "Northfield credit slides.pptx")]),
]
KINDS = [m[0] for _, says in CHATS for m in says]

# The tool a kind has to be done with. A run that got there another way (a script by hand, no check) is not the same work
# for fewer calls, and fails. Letter and conversion are not here: today they are not offered make_document and
# convert_document at all, and the script takes those tools as soon as it can reach them.
NEEDS = {"memo": ("make_document",), "change": ("edit_office_file",), "report": ("make_document",),
         "workbook": ("check_workbook",), "deck": ("make_deck",), "brief": ("check_workbook", "make_document", "make_deck")}


# ---------------------------------------------------------------- the other readers and writers the app calls
UNKNOWN: list[str] = []      # calls the script has no real answer for: ask_budget.py says so


def _slide(planned: dict, fix: bool = False, case: bool = False) -> dict:
    """The full slide for a planned one; fix: with what the app's checks asked for put right; case: of the brief's two slides."""
    keep = {k: v for k, v in planned.items() if k not in ("dashes", "evidence")}
    mine = next((s for s in (CASE_SLIDES if case else SLIDES) if s["node"] == planned.get("node")), {})
    s = {**keep, **{k: v for k, v in mine.items() if k not in ("dashes", "evidence")}}
    if fix and "cagr" in (s.get("chart") or {}):
        s["chart"] = {k: v for k, v in s["chart"].items() if k != "cagr"}
    if fix and s.get("node") == "1.5" and not case:
        first = ("One decision covers all three years of openings", "Northern sites first, because the north takes the "
                 "most stores", "Its first weeks set the standard for staffing, stock and layout")
        gates = (["Budget of 96m riyals approved"], ["Eight leases signed"], ["First store trading"])
        s["steps"] = [{**st, "detail": d, "milestones": g} for st, d, g in zip(s["steps"], first, gates)]
    return s


def _helper(body, trace):
    ms = body["messages"]
    system, user, task = text_of(ms[0]), text_of(ms[-1]), trace.get("task_id") or ""
    step = task.split("slides-")[-1] if "slides-" in task else ""
    case = "$150m" in system + user or "Northfield" in system + user

    def out(o):
        return ("text", json.dumps(o, ensure_ascii=False))
    if task == "self_learn":
        return out({"facts": [], "skills": []})
    if task == "chat-summary":
        # Seen in half of the real chats: 160 tokens are gone before the first word. The app then asks again with more
        # (core/wire.py, SimpleLedger.chat), and remembers for this model that it thinks at length.
        if (body.get("max_tokens") or 0) <= 160:
            return ("spent",)
        return out({"summary": "The user asked for help with an office task and got the finished result."})
    if step.startswith("clarity"):
        return out({"edits": []})
    if system.startswith("You are a reviewer. You did not build"):
        return out({"persona": "a colleague who has to act on this file", "can_do_the_job": True, "problems": [],
                    "pass": True, "also_noticed": "", "actions": []})
    if system.startswith("You match figures to documents"):
        return out({"items": [{"id": int(n), "status": "sourced"} for n in re.findall(r"^\[(\d+)\]", user, re.M)]})
    if system.startswith("You read the files of one piece of work together"):
        return out({"problems": []})
    if step == "intent":
        return out(CASE_INTENT if case else INTENT)
    if step.startswith("synthesis"):
        return out(CASE_SYNTHESIS if case else SYNTHESIS)
    if step == "consult":
        return out({"accept": True, "objections": [], "change": ""})
    if step.startswith("story"):
        return out({"slides": [{k: v for k, v in s.items() if k in PLAN_KEYS} for s in (CASE_SLIDES if case else SLIDES)]})
    if step.startswith("consistency"):
        return out({"conflicts": []})
    if step.startswith("icons"):
        ids = re.findall(r"^\s*(s[\d.]+):", user, re.M)
        return out({"icons": dict(zip(ids, ("clipboard", "key", "warehouse", "coins", "truck", "map", "flag", "cart") * 4))})
    if step.startswith("reader"):
        return out({"slides": [{"n": int(n), "tells": "what the title says", "proves_title": True, "unclear": [],
                                "verdict": "clear"} for n in re.findall(r"^SLIDE (\d+)", user, re.M)]})
    if step.endswith("-tidy") or step.startswith(("fix", "revise")):
        return out(_slide(json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0]), fix=True, case=case))
    if "This slide: " in user:
        return out(_slide(json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0]), case=case))
    UNKNOWN.append(f"{task or '(no task id)'}: {system[:120]!r}")
    return out({})


def reply(body: dict, trace: dict) -> tuple:
    ms = body["messages"]
    at, do = -1, None
    for i, m in enumerate(ms if not trace.get("task_id") else []):
        if m["role"] == "user":
            for _, says in CHATS:
                for _, ask, act, _ in says:
                    if text_of(m).startswith(ask):
                        at, do = i, act
    if do:                                    # the main model, with tools or without
        return do(Turn(body, at))
    if trace.get("task_id") or not body.get("tools"):
        return _helper(body, trace)
    UNKNOWN.append("a chat with none of the asks in it")
    return ("text", "Done.")
