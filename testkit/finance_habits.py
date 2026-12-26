"""Nineteen good finance models with habits a check can take for a mistake, all of invented companies. No finding belongs on any of them.

The first nine each show one harmless habit that was once reported; the others lay their models out in ways of their own.

    cd app && python ../testkit/finance_habits.py [folder]     # prints what the end-of-turn check says about each"""
import datetime as dt

from finance_models import across, book


def weeks_dates():
    """Eight weeks of cash: the week starts are typed once, the week ends are six days later, and years head the block below."""
    c = "BCDEFGHI"
    return book(
        Inputs=[("Assumption", "Value", "Source"), ("Opening cash ($000)", 640, "Bank statement"), ("Sales a week ($000)", 210, "Order book"), ("Customers pay after (weeks)", 2, "Ledger, average of 2026"), ("Wages every second week ($000)", 150, "Payroll"),
                ("Suppliers, share of sales", 0.45, "2026 accounts"), ("Overdraft limit ($000)", 250, "Bank letter"),
                ("Sales a week in December 2026, still unpaid ($000)", 195, "Ledger")],
        Cash_forecast=[["Week starting", dt.date(2027, 1, 4)] + [f"={p}1+7" for p in "BCDEFGH"], ["Week ending"] + [f"={k}1+6" for k in c], ["Week number", 1] + [f"={p}3+1" for p in "BCDEFGH"],
                       ["Opening cash", "=Inputs!B2"] + [f"={p}9" for p in "BCDEFGH"], ["Receipts from customers"] + [f"=IF({k}3>Inputs!$B$4,Inputs!$B$3,Inputs!$B$8)" for k in c],
                       ["Wages"] + [f"=-IF(MOD({k}3,2)=0,Inputs!$B$5,0)" for k in c], ["Suppliers"] + [f"=-Inputs!$B$3*Inputs!$B$6" for _ in c], ["Net movement"] + [f"=SUM({k}5:{k}7)" for k in c], ["Closing cash"] + [f"={k}4+{k}8" for k in c],
                       ["Room under the overdraft"] + [f"={k}9+Inputs!$B$7" for k in c]],
        Checks=[("Check", "Result"), ("Closing cash rolls forward", "=IF(ABS('Cash forecast'!I9-Inputs!B2-SUM('Cash forecast'!B8:I8))<0.5,\"OK\",\"ERROR\")"), ("Cash stays within the overdraft", "=IF(MIN('Cash forecast'!B10:I10)>=0,\"OK\",\"ERROR\")")])


def net_assets():
    """Three statements of a printer, net assets the British way, years typed over two blocks of one sheet."""
    c = "CDE"
    return book(
        Assumptions=[("Driver", "Value", "Source"), ("Sales growth", 0.05, "Order book"), ("Operating margin", 0.12, "2026 accounts"), ("Interest rate", 0.07, "Loan agreement"), ("Tax rate", 0.25, "Law"), ("Receivables, share of sales", 0.15, "2026 accounts"),
                     ("Loan repaid each year (£000)", 200, "Loan agreement"), ("Depreciation (£000)", 300, "Asset register"), ("Capital spending (£000)", 320, "Plan"), ("Dividends, share of profit", 0.4, "Policy")],
        Model=[("£000", 2026, 2027, 2028, 2029, "Source of 2026"), ["Sales", 9000] + [f"={p}2*(1+Assumptions!$B$2)" for p in "BCD"] + ["2026 accounts"], across("Operating profit", "={c}2*Assumptions!$B$3", c, [None]), across("Interest", "={p}18*Assumptions!$B$4", c, [None]),
               across("Tax", "=({c}3-{c}4)*Assumptions!$B$5", c, [None]), across("Profit after tax", "={c}3-{c}4-{c}5", c, [None]), across("Dividends", "={c}6*Assumptions!$B$10", c, [None]), (),
               ("Balance sheet, £000", 2026, 2027, 2028, 2029), ["Fixed assets", 4000] + [f"={p}10+Assumptions!$B$9-Assumptions!$B$8" for p in "BCD"] + ["2026 accounts"], ["Receivables", 1350] + [f"={k}2*Assumptions!$B$6" for k in c] + ["2026 accounts"],
               ["Cash", 500] + [f"={p}12+{k}28" for p, k in zip("BCD", c)] + ["2026 accounts"], ["Total assets"] + [f"=SUM({k}10:{k}12)" for k in "BCDE"], (), ["Payables", 850] + ["=B15", "=C15", "=D15"] + ["2026 accounts"], (), (), ["Bank loan", 2000] + [f"={p}18-Assumptions!$B$7" for p in "BCD"] + ["2026 accounts"],
               ["Total liabilities"] + [f"={k}15+{k}18" for k in "BCDE"], ["Net assets"] + [f"={k}13-{k}19" for k in "BCDE"], ["Total equity", 3000] + [f"={p}21+{k}6-{k}7" for p, k in zip("BCD", c)] + ["2026 accounts"],
               ["Total equity and liabilities"] + [f"={k}19+{k}21" for k in "BCDE"], (), ("Cash flow, £000", 2026, 2027, 2028, 2029), across("Profit plus depreciation", "={c}6+Assumptions!$B$8", c, [None]),
               across("Rise in receivables", "={p}11-{c}11", c, [None]), across("Capital spending, loan and dividends", "=-Assumptions!$B$9-Assumptions!$B$7-{c}7", c, [None]), across("Net cash flow", "=SUM({c}25:{c}27)", c, [None])],
        Checks=[("Check", 2026, 2027, 2028, 2029), ["Net assets equal total equity"] + [f"=ABS(Model!{k}20-Model!{k}21)<0.01" for k in "BCDE"],
                ["Assets equal equity and liabilities"] + [f"=IF(ABS(Model!{k}13-Model!{k}22)<0.01,\"OK\",\"ERROR\")" for k in "BCDE"], ("All checks", "=AND(B2:E2)")])


def exit_table():
    """A buyout whose returns stand in tables: exit value along the top, entry price down the side."""
    return book(
        Inputs=[("Input", "Value", "Source"), ("EBITDA at entry ($m)", 24, "2026 accounts"), ("Entry multiple", 8, "Offer"), ("Debt at entry ($m)", 96, "Term sheet"), ("EBITDA growth", 0.07, "Plan"), ("Exit multiple", 8, "Same as entry"), ("Debt repaid a year ($m)", 9, "Term sheet"), ("Years held", 5, "Fund policy")],
        Returns=[("$m", "Value"), ("Purchase price", "=Inputs!B2*Inputs!B3"), ("Equity invested", "=B2-Inputs!B4"), ("EBITDA at exit", "=Inputs!B2*(1+Inputs!B5)^Inputs!B8"), ("Enterprise value at exit", "=B4*Inputs!B6"), ("Debt at exit", "=Inputs!B4-Inputs!B7*Inputs!B8"),
                 ("Equity value at exit", "=B5-B6"), ("Money multiple", "=B7/B3"), ("IRR", "=B8^(1/Inputs!B8)-1"), (), ("Money multiple by exit value and purchase price",), ("Exit enterprise value ($m)", 220, 260, 300, 340)]
        + [(p, *[f"=({k}$12-$B$6)/($A{r}-Inputs!$B$4)" for k in "BCDE"]) for r, p in enumerate((180, 192, 204, 216), 13)]
        + [(), ("Equity value at exit by exit multiple",), ("Exit multiple", 6, 7, 8, 9, 10), ["Enterprise value"] + [f"=$B$4*{k}19" for k in "BCDEF"], ["Equity value"] + [f"={k}20-$B$6" for k in "BCDEF"], ["IRR"] + [f"=({k}21/$B$3)^(1/Inputs!$B$8)-1" for k in "BCDEF"], (), ("IRR by equity value at exit",), ("Equity value ($m)", 150, 200, 250, 300), ["IRR"] + [f"=({k}25/$B$3)^(1/Inputs!$B$8)-1" for k in "BCDE"]])


def source_below():
    """A price study: the peers' figures stand on the calculation sheet with their source on a line under the block."""
    peers = (("Halden", 41, 118, 905, 96), ("Merrow", 28.5, 240, 1410, 171), ("Tarn & Co", 63, 75, 610, 70), ("Osric", 19.2, 330, 1280, 150))
    return book(
        Model=[("Peer", "Share price ($)", "Shares (m)", "Net debt ($m)", "EBITDA ($m)", "Enterprise value ($m)", "EV / EBITDA")] + [(n, p, s, d - 600, e * 5, f"=B{r}*C{r}+D{r}", f"=F{r}/E{r}") for r, (n, p, s, d, e) in enumerate(peers, 2)]
        + [("Source: annual reports for 2026 and closing prices of 4 December 2026.",), ("Median", None, None, None, None, None, "=MEDIAN(G2:G5)"), (), ("Value of Larkin", "$m"), ("EBITDA", 88), ("Net debt", 140), ("Diluted shares (m)", 52), ("Source: Larkin management accounts, October 2026.",),
           ("Enterprise value", "=B10*G7"), ("Equity value", "=B14-B11"), ("Value per share ($)", "=B15/B12")])


def sales_matrix():
    """Sales by region and product, with a total row and a total column that meet in one cell, twice."""
    r1 = [("North", 120, 80, 45), ("South", 95, 110, 30), ("East", 60, 72, 51)]
    return book(
        Data=[("Units sold (000), 2026", "Doors", "Windows", "Frames"), *r1, ("Source: sales ledger",), (), ("Price ($)", 310, 220, 95, "Price list"), ("Growth in units, 2027", 0.03, 0.05, 0.02, "Sales plan")],
        Forecast=[("Sales 2026 ($000)", "Doors", "Windows", "Frames", "Total")] + [(n, *[f"=Data!{k}{r}*Data!{k}$7" for k in "BCD"], f"=SUM(B{r}:D{r})") for r, (n, *_) in enumerate(r1, 2)] + [("Total", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)", "=SUM(B5:D5)"), (),
                  ("Sales 2027 ($000)", "Doors", "Windows", "Frames", "Total")] + [(n, *[f"={k}{r}*(1+Data!{k}$8)" for k in "BCD"], f"=SUM(B{r + 6}:D{r + 6})") for r, (n, *_) in enumerate(r1, 2)]
        + [("Total", "=SUM(B8:B10)", "=SUM(C8:C10)", "=SUM(D8:D10)", "=SUM(E8:E10)"), ("Growth", *[f"={k}11/{k}5-1" for k in "BCDE"]), ("Share of 2027 sales", *[f"={k}11/$E$11" for k in "BCDE"])],
        Checks=[("Check", "Result"), ("Rows and columns add to the same total", "=ABS(SUM(Forecast!E2:E4)-SUM(Forecast!B5:D5))<=0.5"), ("Shares add to 100%", "=ABS(SUM(Forecast!B13:D13)-1)<0.0001")])


def longer_terms():
    """A wholesaler with an overdraft: more repaid means less interest; customers who pay later mean more."""
    c = "CDEF"
    return book(
        Inputs=[("Input", "Value", "Unit", "Source"), ("Sales", 30000, "$000", "2026 accounts"), ("Sales growth", 0.06, "%", "Plan"), ("EBITDA margin", 0.09, "%", "2026 accounts"), ("Payment term of sales", 45, "days", "Ledger"), ("Suppliers are paid after", 30, "days", "Ledger"),
                ("Cost of goods, share of sales", 0.7, "%", "2026 accounts"), ("Opening bank debt", 6000, "$000", "Bank"), ("Repayment of the loan a year", 500, "$000", "Bank"), ("Interest rate", 0.08, "%", "Bank"), ("Days in a year", 365, "days", "Calendar"), ("Early repayment in 2027", 250, "$000", "Bank")],
        Model=[("$000", 2026, 2027, 2028, 2029, 2030), ["Sales", "=Inputs!B2"] + [f"={p}2*(1+Inputs!$B$3)" for p in "BCDE"], across("EBITDA", "={c}2*Inputs!$B$4", c, [None]), ["Receivables"] + [f"={k}2*Inputs!$B$5/Inputs!$B$11" for k in "BCDEF"],
               ["Payables"] + [f"={k}2*Inputs!$B$7*Inputs!$B$6/Inputs!$B$11" for k in "BCDEF"], ["Trade working capital"] + [f"={k}4-{k}5" for k in "BCDEF"], across("Change in working capital", "={c}6-{p}6", c, [None]),
               across("Term debt, opening", "={p}11", c, [None], "=Inputs!B8"), across("Scheduled repayment", "=MIN({c}8,Inputs!$B$9)", c, [None]), ["Early repayment", None, "=Inputs!B12", 0, 0, 0], across("Term debt, closing", "={c}8-{c}9-{c}10", c, [None]),
               across("Overdraft, opening", "={p}15", c, [None], 0), across("Interest", "=({c}8+{c}12)*Inputs!$B$10", c, [None]), across("Cash need before the overdraft", "={c}7+{c}9+{c}10+{c}13-{c}3", c, [None]), across("Overdraft, closing", "=MAX(0,{c}12+{c}14)", c, [None])])


def money_needed():
    """What a young airline has to raise: losses and costs are shown as positive figures and add to the need."""
    c = "BCD"
    return book(
        Inputs=[("Input", "Value", "Source"), ("Aircraft deposits ($m)", 18, "Contract"), ("Training cost ($m)", 4, "Quote"), ("Safety margin on the need", 0.15, "Board"), ("Probability of default", 0.03, "Rating model"), ("Loss given default", 0.45, "Rating model"), ("Lease exposure ($m)", 120, "Contracts"),
                ("Unexpected loss, share of exposure", 0.06, "Rating model")],
        Forecast=[("$m", "Year 1", "Year 2", "Year 3"), ("Revenue", 12, 46, 95), ("Operating costs", 31, 55, 82), ("Source: business plan of March 2027",), ["Operating loss"] + [f"=MAX(0,{k}3-{k}2)" for k in c], ["Cumulative operating loss", "=B5", "=B6+C5", "=C6+D5"]],
        Funding=[("Funding need", "$m"), ("Operating losses to break-even", "=Forecast!D6"), ("Aircraft deposits", "=Inputs!B2"), ("Training cost", "=Inputs!B3"), ("Need before the margin", "=B2+B3+B4"), ("Safety margin", "=B5*Inputs!B4"), ("Money to raise", "=B5+B6"), (),
                 ("Capital at risk on the leases", "$m"), ("Expected loss", "=Inputs!B5*Inputs!B6*Inputs!B7"), ("Unexpected loss", "=Inputs!B7*Inputs!B8"), ("Total loss to cover", "=B10+B11")])


def dates_in_formulas():
    """Coupons and accrued interest of a bond, thirty days to a month."""
    return book(
        Inputs=[("Input", "Value", "Source"), ("Face value ($)", 1000000, "Prospectus"), ("Coupon", 0.0575, "Prospectus"), ("Clean price (% of face)", 0.982, "Dealer, 1 March 2027"), ("Settlement", dt.date(2027, 3, 4), "Trade ticket"), ("Last coupon", dt.date(2026, 11, 15), "Prospectus"), ("Maturity", dt.date(2031, 11, 15), "Prospectus")],
        Calc=[("Item", "Value"), ("Settlement, two working days after the trade", "=Inputs!B5"), ("Days accrued", "=DAYS360(Inputs!B6,B2)"), ("Coupon a half-year ($)", "=Inputs!B2*Inputs!B3/2"), ("Accrued interest ($)", "=B4*B3/180"), ("Clean value ($)", "=Inputs!B2*Inputs!B4"), ("Dirty value ($)", "=B5+B6"),
              ("Next coupon", "=EDATE(Inputs!B6,6)"), ("Record date, five days before", "=B8-5"), ("Years to maturity", "=YEARFRAC(B2,Inputs!B7)"), ("Yield to maturity", "=YIELD(B2,Inputs!B7,Inputs!B3,Inputs!B4*100,100,2)")],
        Checks=[("Check", "Result"), ("Dirty less clean is the accrued interest", "=ABS(Calc!B7-Calc!B6-Calc!B5)<0.01"), ("Settlement falls before the next coupon", "=Calc!B2<Calc!B8")])


def years_and_regions():
    """Regions down, years across, a total on both sides: one table closes with the sum of the row, the other with the sum of the column."""
    reg = (("Gulf", 40, 0.06), ("Levant", 22, 0.04), ("Maghreb", 31, 0.05), ("Nile", 27, 0.07))
    top = [("Orders ($m)", 2026, 2027, 2028, 2029, 2030, "Total")]
    def block(first, corner):
        rows = [(n, f"=Plan!B{r}" if first == 2 else f"=B{r}*Plan!$D$2", *[f"={p}{first - 2 + r}*(1+Plan!$C{r})" for p in "BCDE"], f"=SUM(B{first - 2 + r}:F{first - 2 + r})") for r, (n, *_) in enumerate(reg, 2)]
        return rows + [("Total", *[f"=SUM({k}{first}:{k}{first + 3})" for k in "BCDEF"], corner)]
    return book(Plan=[("Region", "Orders 2026 ($m)", "Growth", "Margin", "Source"), *[(n, v, g, 0.2 if not k else None, "Sales plan") for k, (n, v, g) in enumerate(reg)]],
                Model=top + block(2, "=SUM(B6:F6)") + [()] + [("Margin ($m)", 2026, 2027, 2028, 2029, 2030, "Total")] + block(9, "=SUM(G9:G12)"))


# ------------------------------------------------------------------ other habits
def one_sheet():
    """Everything on one sheet: inputs on top, the forecast under them, the answer at the end."""
    c = "CDEFG"
    return book(Model=[("Café chain, expansion case",), ("Inputs",), ("New cafés a year", 4, "Plan"), ("Sales per café ($000)", 620, "Average of 2026"), ("Café margin", 0.18, "Average of 2026"), ("Fit-out per café ($000)", 340, "Three quotes"), ("Discount rate", 0.11, "Board"), (),
                       ("$000", "Now", 2027, 2028, 2029, 2030, 2031), ["Cafés open", 0] + [f"={p}10+$B$3" for p in "BCDEF"], across("Sales", "=AVERAGE({p}10,{c}10)*$B$4", c, [None]), across("Café profit", "={c}11*$B$5", c, [None]), across("Fit-out", "=-$B$3*$B$6", c, [None]),
                       across("Cash flow", "={c}12+{c}13", c, [None]), ["Value of the open cafés at the end", None, None, None, None, None, "=G12/$B$7"], across("Total", "={c}14+{c}15", c, [None]), (), ("Net present value ($000)", "=NPV(B7,C16:G16)")])


def newest_first():
    """The accounts as an annual report prints them: the latest year stands on the left."""
    c = "BCDE"
    rows = {"Revenue": (5210, 4890, 4405, 4120), "Cost of sales": (3230, 3080, 2820, 2660), "Administrative costs": (1090, 1010, 930, 880), "Finance costs": (120, 131, 96, 90), "Trade receivables": (640, 615, 540, 498)}
    return book(Historicals=[("Year to 30 June, €000", 2026, 2025, 2024, 2023, "Source")] + [(k, *v, "Annual reports") for k, v in rows.items()],
                Analysis=[("€000", 2026, 2025, 2024, 2023), ["Gross profit"] + [f"=Historicals!{k}2-Historicals!{k}3" for k in c], ["Operating profit"] + [f"={k}2-Historicals!{k}4" for k in c], ["Profit before tax"] + [f"={k}3-Historicals!{k}5" for k in c],
                          ["Gross margin"] + [f"={k}2/Historicals!{k}2" for k in c], ["Operating margin"] + [f"={k}3/Historicals!{k}2" for k in c], ["Growth"] + [f"=Historicals!{k}2/Historicals!{n}2-1" for k, n in zip("BCD", "CDE")], ["Receivable days"] + [f"=Historicals!{k}6/Historicals!{k}2*365" for k in c],
                          ("Average yearly growth, 2023 to 2026", "=(Historicals!B2/Historicals!E2)^(1/3)-1")])


def quarters_and_years():
    """Quarters with the year's total after each four."""
    q, y2 = "BCDE", "GHIJ"
    def row(label, f, total=True):
        return [label] + [f.format(c=k, p=p) for k, p in zip(q, "ABCD")] + ([f"=SUM(B{{r}}:E{{r}})"] if total else [None]) + [f.format(c=k, p=p) for k, p in zip(y2, "EGHI")] + ([f"=SUM(G{{r}}:J{{r}})"] if total else [None])
    rows = [["$000", "Q1 2027", "Q2 2027", "Q3 2027", "Q4 2027", "FY2027", "Q1 2028", "Q2 2028", "Q3 2028", "Q4 2028", "FY2028"], ["Subscribers at the end", "=Drivers!B2+Drivers!$B$3"] + [f"={p}2+Drivers!$B$3" for p in "BCD"] + ["=E2"] + [f"={p}2+Drivers!$B$3" for p in "FGHI"] + ["=J2"],
            row("Subscription revenue", "={c}2*Drivers!$B$4/1000"), row("Hosting cost", "={c}3*Drivers!$B$5"), row("Salaries", "=Drivers!$B$6"), ["Operating result"] + [f"={k}3-{k}4-{k}5" for k in "BCDEFGHIJK"], ["Margin"] + [f"={k}6/{k}3" for k in "BCDEFGHIJK"]]
    return book(Drivers=[("Driver", "Value", "Source"), ("Subscribers at the start", 12000, "Billing system"), ("Net new subscribers a quarter", 900, "Average of 2026"), ("Revenue per subscriber a quarter ($)", 45, "Price list"), ("Hosting, share of revenue", 0.14, "Contract"), ("Salaries a quarter ($000)", 310, "Payroll")],
                Forecast=[[v.replace("{r}", str(r)) if isinstance(v, str) else v for v in x] for r, x in enumerate(rows, 1)])


def actuals_then_plan():
    """Three years of actuals typed on the model itself, then the plan in the same rows."""
    f = "EFG"
    return book(Assumptions=[("Assumption", 2027, 2028, 2029, "Source"), ("Revenue growth", 0.08, 0.07, 0.06, "Management plan"), ("Gross margin", 0.41, 0.415, 0.42, "Management plan"), ("Overheads growth", 0.03, 0.03, 0.03, "Pay deal"), ("Tax rate", 0.24, 0.24, 0.24, "Law")],
                Model=[("SARm", "2024A", "2025A", "2026A", "2027E", "2028E", "2029E", "Source of the actuals"), ["Revenue", 402, 431, 466] + [f"={p}2*(1+Assumptions!{a}2)" for p, a in zip("DEF", "BCD")] + ["Audited accounts"],
                       ["Gross profit", 157, 172, 189] + [f"={k}2*Assumptions!{a}3" for k, a in zip(f, "BCD")] + ["Audited accounts"], ["Overheads", 98, 104, 111] + [f"={p}4*(1+Assumptions!{a}4)" for p, a in zip("DEF", "BCD")] + ["Audited accounts"],
                       ["Operating profit"] + [f"={k}3-{k}4" for k in "BCDEFG"], ["Tax", 14, 16, 19] + [f"={k}5*Assumptions!{a}5" for k, a in zip(f, "BCD")] + ["Audited accounts"], ["Net profit"] + [f"={k}5-{k}6" for k in "BCDEFG"],
                       ["Net margin"] + [f"={k}7/{k}2" for k in "BCDEFG"], ["Growth", None] + [f"={k}2/{p}2-1" for p, k in zip("BCDEF", "CDEFG")]])


def chosen_case():
    """One switch picks the case; the model reads the picked column only."""
    c = "CDEF"
    return book(Scenarios=[("Case in use (1 low, 2 base, 3 high)", 2, "Set by the user"), (), ("Driver", "In use", "Low", "Base", "High", "Source"), *[(n, f"=CHOOSE($B$1,C{r},D{r},E{r})", lo, b, h, "Strategy team, May 2027") for r, (n, lo, b, h) in enumerate(
                    (("Visitors a year (000)", 410, 480, 540), ("Visitor growth", 0.01, 0.03, 0.045), ("Ticket price ($)", 21, 22, 22), ("Running costs ($000)", 7300, 7300, 7400), ("Cost inflation", 0.03, 0.025, 0.02)), 4)]],
                Model=[("$000", 2027, 2028, 2029, 2030, 2031), ["Visitors (000)", "=Scenarios!B4"] + [f"={p}2*(1+Scenarios!$B$5)" for p in "BCDE"], ["Ticket income"] + [f"={k}2*Scenarios!$B$6" for k in "BCDEF"],
                       ["Running costs", "=Scenarios!B7"] + [f"={p}4*(1+Scenarios!$B$8)" for p in "BCDE"], ["Surplus"] + [f"={k}3-{k}4" for k in "BCDEF"]],
                Summary=[("Result", "$000"), ("Surplus over five years", "=SUM(Model!B5:F5)"), ("Lowest year", "=MIN(Model!B5:F5)"), ("Case shown", "=CHOOSE(Scenarios!B1,\"Low\",\"Base\",\"High\")")])


def claims_triangle():
    """An insurer's claims triangle, its development factors and the reserve."""
    tri = [(2022, 410, 620, 700, 730), (2023, 455, 690, 781), (2024, 470, 705), (2025, 520,)]
    rows = [("Accident year", "Year 1", "Year 2", "Year 3", "Year 4")] + [tuple(t) for t in tri] + [("Source: claims system, 31 December 2025, $000",)]
    fac = [("Development", "1 to 2", "2 to 3", "3 to 4"), ("Factor", "=SUM(Triangle!C2:C4)/SUM(Triangle!B2:B4)", "=SUM(Triangle!D2:D3)/SUM(Triangle!C2:C3)", "=Triangle!E2/Triangle!D2"), ("To ultimate", "=B2*C3", "=C2*D3", "=D2")]
    return book(Triangle=rows, Factors=fac,
                Reserve_calc=[("Accident year", "Paid to date", "Factor to ultimate", "Ultimate claims", "Reserve"), (2022, "=Triangle!E2", 1, "=B2*C2", "=D2-B2"), (2023, "=Triangle!D3", "=Factors!D3", "=B3*C3", "=D3-B3"), (2024, "=Triangle!C4", "=Factors!C3", "=B4*C4", "=D4-B4"), (2025, "=Triangle!B5", "=Factors!B3", "=B5*C5", "=D5-B5"),
                              ("Total", "=SUM(B2:B5)", None, "=SUM(D2:D5)", "=SUM(E2:E5)")])


def currencies():
    """A group of three companies in three currencies: averages for the results, closing rates for the balances."""
    ent = [("Lima unit", "PEN", 310, 41, 190), ("Porto unit", "EUR", 92, 11, 60), ("Home unit", "USD", 240, 33, 115)]
    return book(Rates=[("Currency", "Average 2026", "Closing 2026", "Source"), ("PEN", 0.268, 0.265, "Central bank"), ("EUR", 1.09, 1.11, "Central bank"), ("USD", 1, 1, "Own currency")],
                Local=[("Company", "Currency", "Revenue (local m)", "Profit (local m)", "Net assets (local m)", "Source")] + [(*e, "Local accounts") for e in ent],
                Group_model=[("USD m", "Revenue", "Profit", "Net assets", "Margin")] + [(n, f"=Local!C{r}*INDEX(Rates!$B$2:$B$4,MATCH(Local!$B{r},Rates!$A$2:$A$4,0))", f"=Local!D{r}*INDEX(Rates!$B$2:$B$4,MATCH(Local!$B{r},Rates!$A$2:$A$4,0))",
                                                                                         f"=Local!E{r}*INDEX(Rates!$C$2:$C$4,MATCH(Local!$B{r},Rates!$A$2:$A$4,0))", f"=C{r}/B{r}") for r, (n, *_) in enumerate(ent, 2)]
                + [("Before eliminations", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)", "=C5/B5"), ("Sales between the companies", -14, 0, 0, None), ("Group", "=B5+B6", "=C5+C6", "=D5+D6", "=C7/B7"), ("Source of the eliminations: intercompany confirmations",)])


def lease():
    """A lease under IFRS 16, a year in each row."""
    return book(Inputs=[("Input", "Value", "Source"), ("Rent a year, in advance ($000)", 250, "Lease"), ("Rent rises each year", 0.02, "Lease"), ("Borrowing rate", 0.065, "Treasury"), ("Term (years)", 5, "Lease")],
                Schedule=[("Year", "Opening liability", "Payment", "Interest", "Closing liability", "Right of use, opening", "Depreciation", "Right of use, closing", "Discount factor", "Present value")]
                + [(n, "=J8" if n == 1 else f"=E{r - 1}", "=Inputs!$B$2" if n == 1 else f"=C{r - 1}*(1+Inputs!$B$3)", f"=(B{r}-C{r})*Inputs!$B$4", f"=B{r}-C{r}+D{r}", "=J8" if n == 1 else f"=H{r - 1}", "=$F$2/Inputs!$B$5", f"=F{r}-G{r}", f"=1/(1+Inputs!$B$4)^(A{r}-1)", f"=C{r}*I{r}")
                   for n, r in zip(range(1, 6), range(2, 7))] + [(), ("Lease liability at the start", None, None, None, None, None, None, None, None, "=SUM(J2:J6)"), ("Total cost over the term", None, "=SUM(C2:C6)", "=SUM(D2:D6)", None, None, "=SUM(G2:G6)")],
                Checks=[("Check", "Result"), ("The liability ends at zero", "=ABS(Schedule!E6)<0.01"), ("Interest and depreciation equal the payments", "=ABS(Schedule!D9+Schedule!G9-Schedule!C9)<0.01")])


def portfolio():
    """A bond and share portfolio: weights, contributions, tracking and limits."""
    h = [("Government bond 2031", "Bonds", 4.2, 0.031, 5.1, 0.35), ("Bank bond 2029", "Bonds", 2.9, 0.052, 2.7, 0.2), ("World share fund", "Shares", 5.8, 0.094, 0, 0.4), ("Cash", "Cash", 0.6, 0.02, 0, 0.05)]
    return book(Holdings=[("Holding", "Class", "Market value ($m)", "Return 2026", "Duration (years)", "Benchmark weight", "Source")] + [(*x, "Custodian, 31 December 2026") for x in h],
                Analysis=[("Holding", "Weight", "Against the benchmark", "Contribution to return", "Contribution to duration")] + [(x[0], f"=Holdings!C{r}/SUM(Holdings!$C$2:$C$5)", f"=B{r}-Holdings!F{r}", f"=B{r}*Holdings!D{r}", f"=B{r}*Holdings!E{r}") for r, x in enumerate(h, 2)]
                + [("Total", "=SUM(B2:B5)", "=SUM(C2:C5)", "=SUM(D2:D5)", "=SUM(E2:E5)"), (), ("Rates rise by", 0.01, "Stress of the risk policy"), ("Loss on the bonds ($m)", "=E6*B8*SUM(Holdings!C2:C5)"), ("Largest holding", "=MAX(B2:B5)"), ("Limit for one holding", 0.45, "Risk policy"), ("Within the limit", "=IF(B10<=B11,\"Yes\",\"No\")")])


def nav_ar():
    """صندوق عقاري: صافي قيمة الأصول وحركته."""
    return book(
        المدخلات=[("البند", "القيمة", "المصدر"), ("قيمة العقارات في البداية (مليون ريال)", 820, "المقيم"), ("ارتفاع القيمة في السنة", 0.025, "المقيم"), ("صافي الإيجارات (مليون ريال)", 58, "العقود"), ("نمو الإيجارات", 0.03, "العقود"), ("القرض (مليون ريال)", 300, "البنك"), ("سعر الفائدة", 0.06, "البنك"),
                  ("رسوم الإدارة من صافي الأصول", 0.01, "الشروط"), ("نسبة التوزيع", 0.9, "الشروط"), ("عدد الوحدات (مليون)", 50, "السجل")],
        النموذج=[("مليون ريال", 2026, 2027, 2028, 2029), ["قيمة العقارات", "=المدخلات!B2"] + [f"={p}2*(1+المدخلات!$B$3)" for p in "BCD"], ["صافي الإيجارات", None, "=المدخلات!B4"] + [f"={p}3*(1+المدخلات!$B$5)" for p in "CD"], across("الفوائد", "=المدخلات!$B$6*المدخلات!$B$7", "CDE", [None]),
                 across("رسوم الإدارة", "={p}10*المدخلات!$B$8", "CDE", [None]), across("الدخل القابل للتوزيع", "={c}3-{c}4-{c}5", "CDE", [None]), across("التوزيعات", "={c}6*المدخلات!$B$9", "CDE", [None]), ["النقد", 12] + [f"={p}8+{k}6-{k}7" for p, k in zip("BCD", "CDE")],
                 ["القرض"] + ["=المدخلات!$B$6"] * 4, ["صافي قيمة الأصول"] + [f"={k}2+{k}8-{k}9" for k in "BCDE"], ["صافي قيمة الوحدة (ريال)"] + [f"={k}10/المدخلات!$B$10" for k in "BCDE"], ["القرض من قيمة العقارات"] + [f"={k}9/{k}2" for k in "BCDE"]])


def against_plan():
    """Differences against a tolerance: one row's tolerance is a share of revenue, the others' is in points. Ranked by RANK."""
    k = [("Gross margin", 0.41, 0.4, 0.05), ("Staff turnover", 0.12, 0.1, 0.05), ("Net debt ($m)", 212, 190, 0.02), ("Churn", 0.03, 0.028, 0.05), ("Tax rate", 0.24, 0.25, 0.05)]
    rows = [(n, a, b, t, f"=ABS(B{r}-C{r})/{f'(D{r}*B9)' if n[0] == 'N' else f'D{r}'}", f"=RANK(E{r},$E$2:$E$6)") for r, (n, a, b, t) in enumerate(k, 2)]
    return book(Review=[("Measure", "Actual", "Plan", "Tolerance", "Tolerances off plan", "Rank"), *rows, (), ("Source: management accounts, 30 November 2026",), ("Revenue ($m)", 640)])


def dressed(wb):
    """The same workbook the way a bank formats it: typed figures in blue, headings in bold on a dark fill, panes frozen."""
    from openpyxl.styles import Font, PatternFill
    for ws in wb:
        for row in ws.iter_rows():
            words = [c for c in row if isinstance(c.value, str) and not c.value.startswith("=")]
            years = [c for c in row if isinstance(c.value, int) and 1990 <= c.value <= 2100]
            for c in row:
                if c.value is None:
                    continue
                if len(words) + len(years) == sum(x.value is not None for x in row) >= 2 and not (len(words) == 2 and row[1].value and len(row) == 2 and row[0].row > 1):
                    c.font, c.fill = Font(bold=True, color="FFFFFFFF"), PatternFill("solid", fgColor="FF1B2333")
                elif isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                    c.font = Font(color="FF0000FF")
        ws.freeze_panes = "B2"
    return wb


MODELS = {f.__name__: f for f in (weeks_dates, net_assets, exit_table, source_below, sales_matrix, years_and_regions, longer_terms, money_needed, dates_in_formulas,
                                  one_sheet, newest_first, quarters_and_years, actuals_then_plan, chosen_case, claims_triangle, currencies, lease, portfolio, nav_ar, against_plan)}

if __name__ == "__main__":
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    sys.path.insert(0, ".")
    from meshpool_harness import office_finish as O

    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    for name, build in MODELS.items():
        build().save(root / f"{name}.xlsx")
        dressed(build()).save(root / f"{name}_dressed.xlsx")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"), *map(str, sorted(root.glob("*.xlsx")))], capture_output=True, check=True)
    noise = 0
    for name in [f"{m}{d}" for m in MODELS for d in ("", "_dressed")]:
        r = O.check_file(root / "calc", f"{name}.xlsx", render=False, request="Build the model")
        said = [f"[{x['rule']}] {x['message']}" for x in r["fails"] if x["scope"] == "content"]
        noise += len(said)
        print(name, r["error"], *r["unchecked"], *said, sep="\n    ")
    print(f"complaints about {len(MODELS)} good models: {noise}")
