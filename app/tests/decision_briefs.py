"""Five invented decisions, each with the record of what was asked and the pages a good writer would hand in. Used by the tests of
the decision pages and to draw the pictures in docs/plan/finance/pages. No company here exists."""


def ex(kind, head, unit="", **kw):
    return {"kind": kind, "head": head, "unit": unit, **kw}


def pt(label, value=None, **kw):
    return {"label": label, **({"value": value} if value is not None else {}), **kw}


LENDING = {
    "ask": "Two slides for Thursday's credit committee on the Talmere Cold Storage loan: do we lend, and at what price. "
           "The base case and the downside cases are in talmere_model.xlsx.",
    "limit": 2,
    "decisions": [{"id": "d1", "question": "Do we lend €40 million to Talmere Cold Storage?", "options": ["Approve", "Decline"],
                   "answer": "Approve €40 million, senior and secured", "worst": "A loss of €7.5 million if the largest tenant leaves in 2030 and the stores are sold in a hurry"},
                  {"id": "d2", "question": "At what price?", "options": [], "answer": "4.25% over Euribor and a 1.50% fee",
                   "worst": "A 4.1% return on capital"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "Approve"},
         "title": "Approve the €40 million loan to Talmere: the lowest valuation repays it, and only losing the largest tenant puts money at risk",
         "exhibits": [
             ex("path", "Cash covers the debt until 2030, when the largest lease ends", "Cash available over debt service, base case",
                rows=[pt("2027", "1.42x"), pt("2028", "1.38x"), pt("2029", "1.31x"), pt("2030", "1.08x"), pt("2031", "1.35x")],
                line=pt("Covenant", "1.20x")),
             ex("support", "Every valuation stands above the loan", "€ million, low to high",
                rows=[pt("Forced sale", low=44, high=52), pt("Bank valuation", low=58, high=66), pt("Leases, discounted", low=61, high=70)],
                line=pt("Loan", 40)),
             ex("cases", "Money is lost only if the largest tenant leaves", "Loss on the loan, € million", good="below",
                rows=[pt("Base case", 0.0), pt("Rents fall 20%", 0.0), pt("Tenant leaves", 1.8), pt("Tenant leaves, forced sale", 7.5)])],
         "side": [
             {"head": "Before the money moves", "lines": [
                 "Talmere signs a €4.0 million reserve, paid in by the end of 2029",
                 "The largest tenant confirms in writing whether it will renew",
                 "First-ranking security over all six stores and the rent account"]},
             {"head": "If it goes wrong", "lines": [
                 "Worst case: a loss of €7.5 million, 19% of the loan, if the tenant leaves in 2030 and we sell within six months",
                 "Coverage under 1.20x stops payments to the owner"]}],
         "source": "Talmere model, sheets Coverage and Losses; Hartwell valuation report, November 2026"},
        {"decisions": ["d2"], "answers": {"d2": "approve"},
         "title": "Charge 4.25% over Euribor and a 1.50% fee: the loan earns 12.1% on capital, and still clears our 10.0% hurdle if rents fall 20%",
         "exhibits": [
             ex("flow", "Rent reaches us before it reaches the owner", "Payments a year unless a date is given",
                parties=[{"name": "Tenants", "role": "six stores"}, {"name": "Talmere", "role": "borrower"}, {"name": "Us", "role": "lender"}, {"name": "Owner", "role": "Orrin Partners"}],
                payments=[{"from": "Us", "to": "Talmere", "what": "€40.0m loan at closing"},
                          {"from": "Tenants", "to": "Talmere", "what": "€11.9m rent"},
                          {"from": "Talmere", "to": "Us", "what": "€2.7m interest, €2.0m principal"},
                          {"from": "Talmere", "to": "Owner", "what": "What is left, above 1.30x cover"}]),
             ex("cases", "The return clears our hurdle in three cases of four", "Return on capital",
                rows=[pt("Base case", "12.1%"), pt("Rents fall 20%", "10.6%"), pt("Repaid in year 2", "10.2%"), pt("Tenant leaves", "4.1%")],
                line=pt("Hurdle", "10.0%")),
             ex("grid", "Below 4.00% the return depends on the fee", "Return on capital",
                across={"name": "Fee", "labels": ["1.00%", "1.50%", "2.00%"]}, down={"name": "Margin", "labels": ["3.75%", "4.00%", "4.25%", "4.50%"]},
                cells=[["9.1%", "9.8%", "10.5%"], ["10.2%", "10.9%", "11.6%"], ["11.4%", "12.1%", "12.8%"], ["12.5%", "13.2%", "13.9%"]],
                hurdle={"label": "hurdle", "value": "10.0%"}, base=[2, 1])],
         "side": [
             {"head": "Terms to offer", "terms": [["Amount", "€40.0m"], ["Term", "5 years"], ["Margin", "4.25%"], ["Fee", "1.50%, €0.6m"], ["Repaid", "€2.0m a year"], ["Least cover", "1.20x"], ["Most lent", "70% of value"]]},
             {"head": "Where we can give", "lines": ["Fee to 1.00% if the margin holds", "No margin under 4.00%: one repayment in year 2 takes the return under the hurdle"]}],
         "source": "Talmere model, sheets Cash flow and Return; term sheet draft, 3 December 2026"}],
}

EQUITY = {
    "ask": "One page for the investment committee: should we buy Kestrel Therapeutics at $38, and how much.",
    "limit": 1,
    "decisions": [{"id": "d1", "question": "Do we buy Kestrel Therapeutics, and how much?", "options": ["Buy", "Wait for the approval date"],
                   "answer": "Buy, up to 3% of the fund", "worst": "A 55% fall if the drug is rejected"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "Buy"},
         "title": "Buy Kestrel at $38, up to 3% of the fund: the expected return is 27%, and a rejected drug costs the fund 1.7%",
         "exhibits": [
             ex("support", "The price is below every measure of value", "$ per share, low to high",
                rows=[pt("Drug sales, discounted", low=44, high=61), pt("Listed peers", low=41, high=55), pt("Past takeovers", low=48, high=66)], line=pt("Price", 38)),
             ex("cases", "The two good cases hold 65% of the odds", "Return in 18 months, probability in brackets",
                rows=[pt("Approved, fast sales", "85%", chance=20), pt("Approved", "42%", chance=45), pt("Delayed a year", "-12%", chance=25), pt("Rejected", "-55%", chance=10)]),
             ex("path", "Cash lasts through the approval without new shares", "$ million at the end of each half year",
                rows=[pt("H1 27", 310), pt("H2 27", 255), pt("H1 28", 205), pt("H2 28", 240), pt("H1 29", 290)], line=pt("A year's spending", 110))],
         "side": [
             {"head": "How to buy", "lines": ["Start with 1.5% of the fund at $38 or less", "Add 1.5% once the trial data is published in March 2027", "Pay no more than $42: above it the expected return is under 15%"]},
             {"head": "Sell if", "lines": ["The regulator asks for a second trial", "Cash falls under a year's spending"]},
             {"head": "Worst case", "lines": ["A rejection takes 55% off the price: 1.7% of the fund at the full holding"]}],
         "source": "Kestrel annual report 2025; our model, sheets Value and Cases; prices at 12 December 2026",
         "worked": [{"said": "65%", "from": "20% + 45%"}, {"said": "1.7%", "from": "3% * 55%"}]}],
}

BUDGET = {
    "ask": "One slide for the CFO: do we keep the full-year budget after ten months, and what do we do about the gap.",
    "limit": 1,
    "decisions": [{"id": "d1", "question": "Do we keep the budget of €48.0 million?", "options": ["Keep", "Lower the forecast"],
                   "answer": "Lower the forecast to €41.5 million and fix freight first", "worst": "€39.4 million if the new freight contract is late"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "Lower the forecast"},
         "title": "Lower the full-year forecast to €41.5 million and fix freight first: it is the largest part of the €6.5 million gap",
         "exhibits": [
             ex("bridge", "Freight and lost volume took more than price gave back", "Operating profit, € million, full year",
                start=pt("Budget", 48.0), steps=[pt("Volume", -3.1), pt("Price", 2.4), pt("Freight", -4.6), pt("Wages", -1.9), pt("Overheads", 0.7)], end=pt("Forecast", 41.5)),
             ex("path", "The gap opened in July, when the freight rate changed", "Operating profit by month, € million",
                rows=[pt(m, v) for m, v in zip("Mar Apr May Jun Jul Aug Sep Oct".split(), [4.0, 4.1, 3.9, 4.0, 3.2, 3.0, 3.1, 3.3])], line=pt("Budget", 4.0)),
             ex("table", "Three steps win back €3.8 million a year from 2027", "€ million a year",
                columns=["Step", "Worth", "Who", "By"], rows=[["Move 60% of loads to the new carrier", "2.6", "Operations", "31 Jan"], ["Pass the fuel charge to customers", "0.8", "Sales", "1 Mar"], ["Hold 14 open posts", "0.4", "HR", "Now"]])],
         "side": [
             {"head": "To approve today", "lines": ["The forecast of €41.5 million, in place of €48.0 million", "The new freight contract: two years, €11.2 million a year, with a 90-day exit", "No new hires outside safety roles until June"]},
             {"head": "Worst case", "lines": ["€39.4 million if the carrier starts in April instead of January", "The bank covenant still holds: 2.9x debt to profit against a limit of 3.5x"]}],
         "source": "Management accounts to October 2026; forecast workbook, sheet Bridge"}],
}

TREASURY = {
    "ask": "One page for the treasurer: how do we cover the cash dip in the first quarter.",
    "limit": 1,
    "decisions": [{"id": "d1", "question": "How do we cover the dip under the cash floor?", "options": ["Draw the credit line", "Pay suppliers later", "Sell receivables"],
                   "answer": "Draw $10 million of the credit line in week 6", "worst": "Cash of $11.9 million at the lowest point"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "Draw the credit line"},
         "title": "Draw $10 million of the credit line in week 6: cash falls under the $8 million floor in week 8, and this costs least",
         "exhibits": [
             ex("path", "Without a draw, cash is under the floor for two weeks", "Cash at the end of each week, $ million",
                rows=[pt(f"W{i}", v) for i, v in enumerate([18.2, 17.1, 15.4, 16.0, 13.8, 11.9, 9.6, 7.4, 6.1, 8.8, 10.2, 12.4, 13.0], 1)], line=pt("Floor", 8.0)),
             ex("cases", "With it, the floor holds in every case", "Lowest cash after the draw, $ million",
                rows=[pt("Forecast", 16.1), pt("Dollar up 5%", 15.2), pt("Orbel pays late", 12.9), pt("Both", 11.9)], line=pt("Floor", 8.0)),
             ex("table", "The credit line costs least and is ready in two days", "Cost of $10 million for eight weeks",
                columns=["Way", "Cost, $000", "Ready in"], rows=[["Credit line", "92", "2 days"], ["Sell receivables", "148", "3 weeks"], ["Pay suppliers later", "210", "Now"]], mark="Credit line")],
         "side": [
             {"head": "To approve", "lines": ["Draw $10.0 million on 8 February", "Repay it in week 14, once cash without it is back at $13 million", "Tell the bank by 5 February: it asks for three working days"]},
             {"head": "Limits", "lines": ["$25.0 million stays free on the line", "The line needs $5.0 million of cash at every month end"]},
             {"head": "Worst case", "lines": ["Orbel pays two weeks late and the dollar rises 5%: cash is $11.9 million at its lowest"]}],
         "source": "13-week cash forecast, 11 December 2026; credit line agreement, clause 14"}],
}

ARABIC = {
    "ask": "شريحة واحدة للجنة الاستثمار: هل نشتري مستودعات الواحة بمبلغ 120 مليون ريال؟",
    "limit": 1, "lang": "ar",
    "decisions": [{"id": "d1", "question": "هل نشتري مستودعات الواحة؟", "options": ["نشتري", "ننتظر"], "answer": "نشتري بسعر لا يتجاوز 120 مليون ريال",
                   "worst": "عائد سنوي 3.2% إذا غادر المستأجر الأكبر"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "نشتري"},
         "title": "نوصي بشراء مستودعات الواحة بمبلغ 120 مليون ريال: السعر أقل من كل تقييم، والعائد المتوقع 11.4% سنويا",
         "exhibits": [
             ex("path", "الإيجار يغطي أقساط التمويل كل سنة", "نسبة تغطية خدمة الدين",
                rows=[pt("2027", "1.38x"), pt("2028", "1.44x"), pt("2029", "1.29x"), pt("2030", "1.47x"), pt("2031", "1.55x")], line=pt("الحد الأدنى", "1.20x")),
             ex("support", "السعر أقل من كل تقييم", "مليون ريال، من الأدنى إلى الأعلى",
                rows=[pt("صفقات مشابهة", low=126, high=141), pt("تقييم المكتب", low=129, high=138), pt("خصم الإيجارات", low=124, high=147)], line=pt("السعر", 120)),
             ex("cases", "العائد دون هدفنا في حالة واحدة", "العائد السنوي على خمس سنوات",
                rows=[pt("الأساس", "11.4%"), pt("تراجع الإيجار 10%", "9.3%"), pt("مغادرة المستأجر", "3.2%")], line=pt("الهدف", "9.0%"))],
         "side": [
             {"head": "شروط الشراء", "lines": ["تجديد عقد المستأجر الأكبر قبل التوقيع", "تقرير فني خال من عيوب في الأسقف", "ألا يتجاوز السعر 120 مليون ريال في أي تفاوض"]},
             {"head": "أسوأ حالة", "lines": ["إذا غادر المستأجر الأكبر سنة 2029 ينخفض العائد إلى 3.2%، ولا نخسر رأس المال", "نحتفظ باحتياطي 6 ملايين ريال لهذه الحالة"]}],
         "source": "نموذج الواحة، ورقتا التغطية والعائد؛ تقرير التقييم، نوفمبر 2026"}],
}

# A monthly report that continues an earlier one: a corrected figure, two points September left open, and a cause no file gives.
REPORT = {
    "ask": "One slide for the board on October, like September's. September's report said the second oven in Harl would open in October and that a new hotel contract would replace the lost one.",
    "limit": 1,
    "decisions": [{"id": "d1", "question": "Do we hold the full-year forecast of €131.0 million?", "options": ["Hold", "Lower the forecast"],
                   "answer": "Hold it", "value": "Hold", "worst": "€129.6 million if November and December each fall as short as October"}],
    "pages": [
        {"decisions": ["d1"], "answers": {"d1": "Hold"},
         "title": "Hold the forecast result of €131.0 million for the year: October fell €0.7 million short, and our own shops are the gap",
         "exhibits": [
             ex("table", "October's result is €0.7 million under budget", "€ million, October 2026", columns=["", "Actual", "Budget", "Difference"], mark="Result",
                rows=[["Sales", "41.3", "42.0", "(0.7)"], ["Flour and energy, corrected", "18.4", "18.5", "0.1"], ["Wages", "12.2", "12.2", "0.0"], ["Result", "10.7", "11.4", "(0.7)"]]),
             ex("bridge", "Own shops sold less; wholesale sold a little more", "Sales, € million, October 2026",
                start=pt("Budget", 42.0), steps=[pt("Own shops", -0.9), pt("Wholesale", 0.2)], end=pt("Actual", 41.3))],
         "side": [
             {"head": "Corrected in October", "lines": ["Flour is €0.3 million lower than in the ledger: one delivery was booked twice, and accounts take it out in November"]},
             {"head": "Open since September", "lines": ["The second oven in Harl opened on 6 October, as announced"]},
             {"head": "The full-year result", "lines": ["€131.0 million, with October as it came in", "Worst case €129.6 million, if November and December each fall as short as October"]}],
         "ask": ["Why did our own shops sell €0.9 million less than planned in October? The head of shops would know.",
                 "September's report said a new hotel contract would replace the lost one. Was it signed? No file says."],
         "source": "Ledger and budget, October 2026; report for September 2026"}],
}

ALL = {"lending": LENDING, "equity": EQUITY, "budget": BUDGET, "treasury": TREASURY, "arabic": ARABIC}
