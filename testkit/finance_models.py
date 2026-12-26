"""Good finance models of invented companies, each built in its own way, and faults planted in copies of them.

Other trades than planted_faults.py, in English, French and Arabic, with periods across or down, by week, month, quarter and year, and years that
end in March or June. MODELS: {name: builder}. FAULTS: {name: (model, [(sheet, cell, value)...], words a finding must have one of)}."""
from openpyxl import Workbook


def book(**sheets) -> Workbook:
    """{sheet: (first row, rows)}; {c} in a formula row stands for the column letter, {p} for the one before."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name.replace("_", " "))
        for r in rows:
            ws.append(list(r))
    return wb


def across(label, formula, cols, lead=(), first=None):
    """One row: the same formula in every column, {c} its letter and {p} the letter before; `first` for the first column."""
    out = [label, *lead]
    for k, c in enumerate(cols):
        p = chr(ord(c) - 1)
        out.append((first if first is not None and not k else formula.format(c=c, p=p, n=chr(ord(c) + 1))) if formula is not None else None)
    return out


def lbo_fr():
    """Reprise d'une boulangerie industrielle, exercices clos le 31 mars."""
    c = "CDEFG"
    return book(
        Hypotheses=[("Hypothèses (en milliers d'euros)",), ("Libellé", "Valeur", "Source"), ("Chiffre d'affaires 2026", 48000, "Comptes 2026"), ("Croissance du chiffre d'affaires", 0.04, "Plan"),
                    ("Marge d'EBITDA", 0.16, "Plan"), ("Investissements en % du CA", 0.03, "Plan"), ("Taux d'impôt", 0.25, "Loi"), ("Multiple d'acquisition", 7, "Offre"),
                    ("Multiple de sortie", 7, "Prudence"), ("Emprunt senior", 26000, "Lettre de la banque"), ("Taux d'intérêt", 0.055, "Lettre de la banque"), ("Remboursement annuel", 3000, "Lettre de la banque"),
                    ("Dotation aux amortissements", 1300, "Plan"), ("Frais de transaction", 900, "Devis")],
        Emplois_ressources=[("En milliers d'euros",), ("Emplois", "Montant"), ("Prix d'acquisition", "=Hypotheses!B3*Hypotheses!B5*Hypotheses!B8"), ("Frais de transaction", "=Hypotheses!B14"), ("Total des emplois", "=SUM(B3:B4)"),
                            ("Ressources", None), ("Emprunt senior", "=Hypotheses!B10"), ("Apport en fonds propres", "=B5-B7"), ("Total des ressources", "=B7+B8")],
        Projections=[("En milliers d'euros", "31/03/2026", "31/03/2027", "31/03/2028", "31/03/2029", "31/03/2030", "31/03/2031"),
                     ["Chiffre d'affaires", "=Hypotheses!B3"] + [f"={p}2*(1+Hypotheses!$B$4)" for p in "BCDEF"],
                     ["EBITDA"] + [f"={k}2*Hypotheses!$B$5" for k in "BCDEFG"],
                     across("Dotation aux amortissements", "=Hypotheses!$B$13", c, [None]), across("Résultat d'exploitation", "={c}3-{c}4", c, [None]),
                     across("Charges d'intérêts", "={c}12*Hypotheses!$B$11", c, [None]), across("Résultat avant impôt", "={c}5-{c}6", c, [None]),
                     across("Impôt sur les sociétés", "=MAX(0,{c}7)*Hypotheses!$B$7", c, [None]), across("Résultat net", "={c}7-{c}8", c, [None]),
                     across("Investissements", "={c}2*Hypotheses!$B$6", c, [None]), across("Flux de trésorerie disponible", "={c}9+{c}4-{c}10", c, [None]),
                     across("Dette à l'ouverture", "={p}14", c, [None], "=Emplois_ressources!B7".replace("_", " ").replace("Emplois ressources", "'Emplois ressources'")),
                     across("Remboursement", "=MIN(Hypotheses!$B$12,{c}12)", c, [None]), across("Dette à la clôture", "={c}12-{c}13", c, [None]),
                     across("Dette / EBITDA", "={c}14/{c}3", c, [None]), across("Couverture des intérêts", "={c}3/{c}6", c, [None]),
                     across("Trésorerie à l'ouverture", "={p}19", c, [None], 0), across("Variation de trésorerie", "={c}11-{c}13", c, [None]), across("Trésorerie à la clôture", "={c}17+{c}18", c, [None])],
        Rendement=[("En milliers d'euros", "Valeur"), ("Valeur d'entreprise à la sortie", "=Projections!G3*Hypotheses!B9"), ("Dette nette à la sortie", "=Projections!G14-Projections!G19"),
                   ("Valeur des fonds propres", "=B2-B3"), ("Apport en fonds propres", "='Emplois ressources'!B8"), ("Multiple du capital investi", "=B4/B5"), ("TRI", "=B6^(1/5)-1")],
        Controles=[("Contrôle", "Résultat"), ("Emplois = ressources", "=IF(ABS('Emplois ressources'!B5-'Emplois ressources'!B9)<1,\"OK\",\"ERREUR\")"),
                   ("La dette ne devient pas négative", "=IF(MIN(Projections!C14:G14)>=0,\"OK\",\"ERREUR\")")])


def cash13():
    """Thirteen weeks of cash of a furniture importer."""
    cols = "BCDEFGHIJKLMN"
    return book(
        Assumptions=[("Item", "Value", "Unit", "Basis"), ("Opening cash", 420, "$000", "Bank statement 2 January"), ("Weekly sales receipts", 310, "$000", "Run rate"), ("Receipts growth a week", 0.01, "%", "Season"),
                     ("Payroll every second week", 185, "$000", "Payroll report"), ("Rent, first week of the month", 60, "$000", "Lease"), ("Supplier payments, % of receipts", 0.55, "%", "Last year"),
                     ("Minimum cash", 150, "$000", "Facility letter"), ("Revolver interest rate", 0.09, "% a year", "Facility letter"), ("Revolver opening balance", 500, "$000", "Bank statement 2 January")],
        Cash_flow=[["$000"] + [f"Week {k}" for k in range(1, 14)],
                   ["Opening cash", "=Assumptions!B2"] + [f"={chr(ord(c) - 1)}10" for c in cols[1:]],
                   ["Customer receipts", "=Assumptions!B3"] + [f"={chr(ord(c) - 1)}3*(1+Assumptions!$B$4)" for c in cols[1:]],
                   ["Supplier payments"] + [f"=-{c}3*Assumptions!$B$7" for c in cols], ["Payroll"] + [(f"=-Assumptions!$B$5" if k % 2 else 0) for k in range(13)],
                   ["Rent"] + [("=-Assumptions!$B$6" if k % 4 == 0 else 0) for k in range(13)], ["Revolver interest"] + ["=-Assumptions!$B$10*Assumptions!$B$9/52"] * 13,
                   ["Total payments"] + [f"=SUM({c}4:{c}7)" for c in cols], ["Net cash flow"] + [f"={c}3+{c}8" for c in cols], ["Closing cash"] + [f"={c}2+{c}9" for c in cols],
                   ["Headroom over minimum cash"] + [f"={c}10-Assumptions!$B$8" for c in cols]],
        Summary=[("Measure", "$000"), ("Total receipts, 13 weeks", "=SUM('Cash flow'!B3:N3)"), ("Total payments, 13 weeks", "=SUM('Cash flow'!B8:N8)"), ("Closing cash, week 13", "='Cash flow'!N10"),
                 ("Lowest closing cash", "=MIN('Cash flow'!B10:N10)"), ("Lowest headroom", "=MIN('Cash flow'!B11:N11)")],
        Checks=[("Check", "Result"), ("Cash moves by the net flows", "=ABS(Summary!B4-(Assumptions!B2+Summary!B2+Summary!B3))<0.5")])


def budget_rows():
    """A clinic group's year against budget, the months down the side."""
    m = ["Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026"]
    a, bu = [812, 830, 861, 905, 890, 846], [800, 820, 850, 880, 890, 860]
    sa, sb = [402, 405, 411, 430, 428, 421], [400, 402, 405, 410, 412, 412]
    rows = [("Riverbend Clinics, year ending June 2027, $000",), ("Month", "Actual revenue", "Budget revenue", "Variance", "Variance %", "Actual staff cost", "Budget staff cost", "Actual contribution", "Budget contribution")]
    rows += [(m[k], a[k], bu[k], f"=B{k + 3}-C{k + 3}", f"=D{k + 3}/C{k + 3}", sa[k], sb[k], f"=B{k + 3}-F{k + 3}", f"=C{k + 3}-G{k + 3}") for k in range(6)]
    rows += [("Total", "=SUM(B3:B8)", "=SUM(C3:C8)", "=B9-C9", "=D9/C9", "=SUM(F3:F8)", "=SUM(G3:G8)", "=B9-F9", "=C9-G9")]
    return book(Months=rows, Forecast=[("$000", "Value"), ("Revenue to date", "=Months!B9"), ("Budget, rest of the year", 5300), ("Run rate against budget", "=Months!B9/Months!C9"),
                                       ("Outlook for the rest of the year", "=B3*B4"), ("Outlook, full year", "=B2+B5"), ("Budget, full year", "=Months!C9+B3"), ("Gap to budget", "=B6-B7")])


def group():
    """Three companies, their currencies, and the group."""
    def entity(rev, cost, da, cash, debt):
        return [("Local currency, millions", "FY2026", "FY2027"), ("Revenue", rev, f"=B2*(1+Rates!$B$8)"), ("Operating costs", cost, "=B3*(1+Rates!$B$9)"), ("EBITDA", "=B2-B3", "=C2-C3"), ("Depreciation", da, da),
                ("EBIT", "=B4-B5", "=C4-C5"), ("Cash", cash, f"=B7+C4"), ("Debt", debt, debt)]
    r = [("Exchange rates to USD", "FY2026", "FY2027"), ("SAR average rate", 0.2667, 0.2667), ("SAR closing rate", 0.2667, 0.2667), ("EUR average rate", 1.08, 1.09), ("EUR closing rate", 1.1, 1.12), ("USD", 1, 1),
         ("Growth", "Value"), ("Revenue growth", 0.05), ("Cost growth", 0.03)]
    g = [("USD millions", "Gulf", "Europe", "America", "Total", "Eliminations", "Group")]
    for k, (lab, row, rate) in enumerate((("Revenue FY2027", 2, "avg"), ("Operating costs FY2027", 3, "avg"), ("Depreciation FY2027", 5, "avg"), ("Cash at 31 December 2027", 7, "end"), ("Debt at 31 December 2027", 8, "end")), 2):
        s, e = ("Rates!$C$2", "Rates!$C$4") if rate == "avg" else ("Rates!$C$3", "Rates!$C$5")
        g.append((lab, f"=Gulf!C{row}*{s}", f"=Europe!C{row}*{e}", f"=America!C{row}*Rates!$C$6", f"=SUM(B{k}:D{k})", {2: -4, 3: -4}.get(k, 0), f"=E{k}+F{k}"))
    g += [("EBITDA FY2027", *[f"={c}2-{c}3" for c in "BCDEFG"]), ("EBIT FY2027", *[f"={c}7-{c}4" for c in "BCDEFG"]), ("Net debt", *[f"={c}6-{c}5" for c in "BCDEFG"]), ("Net debt / EBITDA", *[f"={c}9/{c}7" for c in "BCDE"], None, "=G9/G7")]
    return book(Rates=r, Gulf=entity(300, 220, 12, 25, 90), Europe=entity(140, 118, 6, 14, 40), America=entity(95, 71, 4, 9, 22), Group=g)


def dcf_june():
    """A packaging company, years to June, cash flows down the side."""
    rows = [("Year ending 30 June", "Revenue", "EBITDA", "Depreciation", "EBIT", "Tax on EBIT", "Capex", "Increase in working capital", "Free cash flow", "Discount factor", "Present value")]
    for k in range(5):
        r = k + 2
        prev = "Drivers!$C$3" if not k else f"B{r - 1}"
        rows.append((f"FY{2027 + k}", f"={prev}*(1+Drivers!$C$4)", f"=B{r}*Drivers!$C$5", f"=B{r}*Drivers!$C$6", f"=C{r}-D{r}", f"=E{r}*Drivers!$C$7", f"=B{r}*Drivers!$C$8", f"=(B{r}-{prev})*Drivers!$C$9",
                     f"=E{r}-F{r}+D{r}-G{r}-H{r}", f"=1/(1+Drivers!$C$10)^{k + 1}", f"=I{r}*J{r}"))
    return book(
        Drivers=[("Halden Packaging, valuation drivers",), ("Driver", "Unit", "Value", "Source"), ("Revenue FY2026", "$m", 640, "Annual report FY2026"), ("Revenue growth", "%", 0.05, "Order book"), ("EBITDA margin", "%", 0.21, "Average of three years"),
                 ("Depreciation, % of revenue", "%", 0.04, "Average of three years"), ("Tax rate", "%", 0.25, "Statutory"), ("Capex, % of revenue", "%", 0.05, "Plan"), ("Working capital, % of extra revenue", "%", 0.12, "Average of three years"),
                 ("WACC", "%", 0.09, "Build-up"), ("Terminal growth", "%", 0.02, "Inflation target"), ("Net debt", "$m", 310, "Annual report FY2026"), ("Diluted shares", "m", 82, "Annual report FY2026")],
        Cash_flows=rows,
        Value=[("$m", "Value"), ("Present value of the forecast", "=SUM('Cash flows'!K2:K6)"), ("Terminal value", "='Cash flows'!I6*(1+Drivers!C11)/(Drivers!C10-Drivers!C11)"), ("PV of terminal value", "=B3*'Cash flows'!J6"),
               ("Enterprise value", "=B2+B4"), ("Net debt", "=Drivers!C12"), ("Equity value", "=B5-B6"), ("Value per share ($)", "=B7/Drivers!C13"), ("Terminal value share of EV", "=B4/B5")],
        Checks=[("Check", "Result"), ("Growth is below the WACC", "=Drivers!C11<Drivers!C10"), ("EV rebuilt with NPV", "=ABS(NPV(Drivers!C10,'Cash flows'!I2:I6)+Value!B4-Value!B5)<0.01")])


def bonds():
    """A small bond portfolio and one bond worked out year by year, the years down the side."""
    cf = [("Year", "Coupon", "Principal repayment", "Cash flow", "Discount factor", "Present value")]
    for k in range(1, 6):
        cf.append((f"Year {k}", "=Bond!$B$2*Bond!$B$3", "=Bond!$B$2" if k == 5 else 0, f"=B{k + 1}+C{k + 1}", f"=1/(1+Bond!$B$4)^{k}", f"=D{k + 1}*E{k + 1}"))
    cf.append(("Price", None, None, "=SUM(D2:D6)", None, "=SUM(F2:F6)"))
    hold = [("Holding", "Market value ($m)", "Weight", "Yield", "Duration (years)")]
    data = [("Port authority 2031", 24, 0.047, 4.1), ("Utility 2029", 18, 0.052, 2.6), ("Telecom 2033", 15, 0.058, 5.9), ("Retail 2028", 8, 0.069, 1.7)]
    hold += [(n, mv, f"=B{k}/$B$6", y, d) for k, (n, mv, y, d) in enumerate(data, 2)]
    hold += [("Total", "=SUM(B2:B5)", "=SUM(C2:C5)", "=SUMPRODUCT(C2:C5,D2:D5)", "=SUMPRODUCT(C2:C5,E2:E5)")]
    return book(Bond=[("Term", "Value"), ("Face value ($)", 1000), ("Coupon rate", 0.05), ("Yield to maturity", 0.056), ("Price ($)", "='Bond flows'!F7"), ("Price, % of face", "=B5/B2")], Bond_flows=cf, Portfolio=hold,
                Stress=[("Rate move", "Change in value ($m)"), ("Yields +100bps", "=-Portfolio!B6*Portfolio!E6*0.01"), ("Yields +200bps", "=-Portfolio!B6*Portfolio!E6*0.02")])


def statements():
    """Three statements of a dairy, millions of Egyptian pounds, balance sheet rolled forward."""
    c = "CDE"
    t = [("EGP m", "2026A", "2027F", "2028F", "2029F"),
         ["Revenue", 1500] + [f"={p}2*(1+Inputs!$B$2)" for p in "BCD"], ["Cost of sales", 1020] + [f"={k}2*Inputs!$B$3" for k in c], ["Gross profit"] + [f"={k}2-{k}3" for k in "BCDE"],
         ["Operating expenses", 210] + [f"={k}2*Inputs!$B$4" for k in c], ["EBITDA"] + [f"={k}4-{k}5" for k in "BCDE"], ["Depreciation", 60] + ["=Inputs!$B$5"] * 3, ["EBIT"] + [f"={k}6-{k}7" for k in "BCDE"],
         ["Interest expense", 40] + [f"={p}23*Inputs!$B$6" for p in "BCD"], ["Profit before tax"] + [f"={k}8-{k}9" for k in "BCDE"], ["Income tax", 38.25] + [f"={k}10*Inputs!$B$7" for k in c], ["Net income"] + [f"={k}10-{k}11" for k in "BCDE"],
         ("Balance sheet",),
         ["Cash", 120] + [f"={k}36" for k in c], ["Receivables", 205] + [f"={k}2*Inputs!$B$8/365" for k in c], ["Inventory", 140] + [f"={k}3*Inputs!$B$9/365" for k in c], ["Fixed assets", 700] + [f"={p}17+{k}30-{k}7" for p, k in zip("BCD", c)],
         ["Total assets"] + [f"=SUM({k}14:{k}17)" for k in "BCDE"], ("Funding",), ["Payables", 170] + [f"={k}3*Inputs!$B$10/365" for k in c], ["Share capital", 300, "=B21", "=C21", "=D21"], ["Retained earnings", 295] + [f"={p}22+{k}12-{k}33" for p, k in zip("BCD", c)],
         ["Bank loan", 400] + [f"={p}23-{k}32" for p, k in zip("BCD", c)], ["Total liabilities and equity"] + [f"=SUM({k}20:{k}23)" for k in "BCDE"],
         ("Cash flow",), across("Net income", "={c}12", c, [None]), across("Depreciation", "={c}7", c, [None]), across("Increase in working capital", "=({c}15+{c}16-{c}20)-({p}15+{p}16-{p}20)", c, [None]),
         across("Cash from operations", "={c}26+{c}27-{c}28", c, [None]), across("Capex", "=Inputs!$B$11", c, [None]), across("Free cash flow", "={c}29-{c}30", c, [None]), across("Loan repayment", "=Inputs!$B$12", c, [None]),
         across("Dividends", "={c}12*Inputs!$B$13", c, [None]), across("Net cash flow", "={c}31-{c}32-{c}33", c, [None]), across("Opening cash", "={p}14", c, [None]), across("Closing cash", "={c}35+{c}34", c, [None])]
    t[0] += ("Source",)
    for r in t[1:23]:
        if len(r) > 2:
            r.append("Audited accounts 2026")
    return book(Inputs=[("Assumption", "Value", "Unit"), ("Revenue growth", 0.12, "%"), ("Cost of sales, % of revenue", 0.68, "%"), ("Operating expenses, % of revenue", 0.14, "%"), ("Depreciation", 65, "EGP m"), ("Interest rate", 0.18, "%"),
                        ("Tax rate", 0.225, "%"), ("Receivable days", 50, "days"), ("Inventory days", 48, "days"), ("Payable days", 60, "days"), ("Capex", 80, "EGP m"), ("Loan repayment", 60, "EGP m"), ("Dividend payout", 0.3, "%")],
                Statements=t, Checks=[("Check", "2026A", "2027F", "2028F", "2029F"), ["Balance sheet balances"] + [f"=ABS(Statements!{k}18-Statements!{k}24)<0.1" for k in "BCDE"],
                                      ["Cash ties to the balance sheet", None] + [f"=ABS(Statements!{k}36-Statements!{k}14)<0.1" for k in c]])


def loan_ar():
    """قرض تطوير عقاري بأرباع السنة."""
    cols = "BCDEFGHI"
    q = [f"Q{(k % 4) + 1} {2027 + k // 4}" for k in range(8)]
    return book(
        المدخلات=[("البند", "القيمة", "الوحدة"), ("مبلغ القرض", 80, "مليون ريال"), ("سعر الفائدة السنوي", 0.08, "%"), ("السداد كل ربع", 5, "مليون ريال"), ("الإيجار الفصلي", 9, "مليون ريال"), ("مصاريف التشغيل من الإيرادات", 0.2, "%"), ("قيمة الضمان", 130, "مليون ريال"),
                  ("نسبة القرض إلى القيمة القصوى", 0.65, "%"), ("نسبة تغطية خدمة الدين الدنيا", 1.0, "x")],
        الجدول=[["مليون ريال", *q], ["الإيرادات"] + ["=المدخلات!$B$5"] * 8, ["مصاريف التشغيل"] + [f"={c}2*المدخلات!$B$6" for c in cols], ["صافي الدخل التشغيلي"] + [f"={c}2-{c}3" for c in cols],
                ["رصيد القرض الافتتاحي", "=المدخلات!B2"] + [f"={chr(ord(c) - 1)}8" for c in cols[1:]], ["مصروف الفائدة"] + [f"={c}5*المدخلات!$B$3/4" for c in cols], ["سداد القرض"] + ["=المدخلات!$B$4"] * 8,
                ["رصيد القرض الختامي"] + [f"={c}5-{c}7" for c in cols], ["خدمة الدين"] + [f"={c}6+{c}7" for c in cols], ["نسبة تغطية خدمة الدين"] + [f"={c}4/{c}9" for c in cols], ["نسبة القرض إلى القيمة"] + [f"={c}8/المدخلات!$B$7" for c in cols]],
        السيناريوهات=[("مليون ريال", "الحالة الأساسية", "انخفاض الإيجار 20%"), ("الإيرادات السنوية", "=SUM(الجدول!B2:E2)", "=B2*(1-0.2)"), ("مصاريف التشغيل", "=B2*المدخلات!B6", "=C2*المدخلات!B6"), ("صافي الدخل التشغيلي", "=B2-B3", "=C2-C3"),
                      ("خدمة الدين", "=SUM(الجدول!B9:E9)", "=SUM(الجدول!B9:E9)"), ("نسبة تغطية خدمة الدين", "=B4/B5", "=C4/C5")],
        الاختبارات=[("اختبار", "النتيجة"), ("القرض يتحرك مع السداد", "=IF(ABS(الجدول!I8-(المدخلات!B2-SUM(الجدول!B7:I7)))<0.01,\"سليم\",\"خطأ\")"), ("القرض ضمن الحد", "=IF(MAX(الجدول!B11:I11)<=المدخلات!B8,\"ملتزم\",\"مخالف\")")])


def captable():
    """A software company raises a round; the exit is shared by rank."""
    return book(
        Round=[("Term", "Value", "Unit"), ("Pre-money valuation", 40, "$m"), ("New investment", 10, "$m"), ("Post-money valuation", "=B2+B3", "$m"), ("New investor ownership", "=B3/B4", "%"), ("Existing shares", 8, "m"), ("New shares", "=B6*B5/(1-B5)", "m"),
               ("Price per share", "=B3/B7", "$"), ("Cash in the bank today", 3.2, "$m"), ("Monthly cash burn", 0.6, "$m"), ("Runway today (months)", "=B9/B10", "months"), ("Pro forma cash after the round", "=B9+B3", "$m"), ("Runway after the round (months)", "=B12/B10", "months")],
        Exit=[("$m", "Low exit", "Base exit", "High exit"), ("Exit proceeds", 12, 60, 150), ("Loan repaid first", "=MIN(B2,Claims!$B$2)", "=MIN(C2,Claims!$B$2)", "=MIN(D2,Claims!$B$2)"), ("Left after the loan", "=B2-B3", "=C2-C3", "=D2-D3"),
              ("Preferred, 1x preference", *[f"=MIN({c}4,Claims!$B$3)" for c in "BCD"]), ("Left for common", *[f"={c}4-{c}5" for c in "BCD"]), ("Probability", 0.3, 0.5, 0.2), ("Expected common proceeds", "=SUMPRODUCT(B6:D6,B7:D7)")],
        Claims=[("Claim", "$m"), ("Venture loan", 5), ("Preferred preference", 10)],
        Users=[("Metric", "2026", "2027", "2028"), ("Customers", 400, "=B2*(1+C4-C5)", "=C2*(1+D4-D5)"), ("Price per customer ($000)", 12, 12.5, 13), ("New customer rate", None, 0.6, 0.5), ("Churn", None, 0.1, 0.08), ("Revenue ($m)", "=B2*B3/1000", "=C2*C3/1000", "=D2*D3/1000"),
               ("Revenue growth", None, "=C6/B6-1", "=D6/C6-1")])


def pricing():
    """A price study for a cement plant: three prices, the volume that answers, the profit."""
    return book(
        Base=[("Fact", "Value", "Unit"), ("Price today", 62, "$ per tonne"), ("Volume today", 1.4, "m tonnes"), ("Variable cost", 38, "$ per tonne"), ("Fixed costs", 18, "$m"), ("Price elasticity", -0.8, "ratio")],
        Options=[("Measure", "Today", "Price +5%", "Price +10%", "Price -5%"), ("Price change", 0, 0.05, 0.1, -0.05), ("Price ($ per tonne)", *[f"=Base!$B$2*(1+{c}2)" for c in "BCDE"]), ("Volume (m tonnes)", *[f"=Base!$B$3*(1+{c}2*Base!$B$6)" for c in "BCDE"]),
                 ("Revenue ($m)", *[f"={c}3*{c}4" for c in "BCDE"]), ("Variable costs ($m)", *[f"={c}4*Base!$B$4" for c in "BCDE"]), ("Contribution ($m)", *[f"={c}5-{c}6" for c in "BCDE"]), ("Fixed costs ($m)", *["=Base!$B$5"] * 4), ("EBITDA ($m)", *[f"={c}7-{c}8" for c in "BCDE"]),
                 ("EBITDA margin", *[f"={c}9/{c}5" for c in "BCDE"])],
        Peers=[("Plant", "EV ($m)", "EBITDA ($m)", "EV / EBITDA"), ("Northern", 480, 61, "=B2/C2"), ("Lakeside", 350, 42, "=B3/C3"), ("Granite", 610, 79, "=B4/C4"), ("Median", None, None, "=MEDIAN(D2:D4)")])


def lending():
    """A lender's book: loans down the side, expected loss, a delay study."""
    rows = [("Loan", "Balance ($m)", "Interest rate", "Annual interest ($m)", "Collateral value ($m)", "LTV", "Probability of default", "Loss given default", "Expected loss ($m)")]
    data = [("Hotel A", 32, 0.085, 51, 0.03, 0.35), ("Office B", 45, 0.08, 66, 0.05, 0.4), ("Retail C", 18, 0.095, 24, 0.08, 0.45), ("Logistics D", 27, 0.0775, 48, 0.02, 0.25), ("Housing E", 39, 0.0825, 62, 0.025, 0.3), ("School F", 12, 0.08, 21, 0.015, 0.3)]
    rows += [(n, bal, r, f"=B{k}*C{k}", col, f"=B{k}/E{k}", pd, lgd, f"=B{k}*G{k}*H{k}") for k, (n, bal, r, col, pd, lgd) in enumerate(data, 2)]
    rows += [("Total", "=SUM(B2:B7)", "=D8/B8", "=SUM(D2:D7)", "=SUM(E2:E7)", "=B8/E8", None, None, "=SUM(I2:I7)")]
    return book(Book=rows, Recovery=[("Sale of the hotel", "On time", "Delay of 6 months", "Delay of 12 months"), ("Sale price ($m)", 44, 44, 44), ("Costs of the wait ($m)", 0, 1.5, 3), ("Discount rate", 0.1, 0.1, 0.1), ("Years to the sale", 1, 1.5, 2),
                                    ("Recovery, present value ($m)", *[f"=({c}2-{c}3)/(1+{c}4)^{c}5" for c in "BCD"]), ("Recovery, % of balance", *[f"=MIN(1,{c}6/Book!$B$2)" for c in "BCD"])],
                Tests=[("Covenant", "Actual", "Limit", "Result"), ("LTV", "=Book!F8", 0.7, "=IF(B2<=C2,\"Pass\",\"Breach\")"), ("Largest loan, share of the book", "=MAX(Book!B2:B7)/Book!B8", 0.3, "=IF(B3<=C3,\"Pass\",\"Breach\")")])


def realestate():
    """A logistics building bought, let, and sold; cases by switch."""
    c = "CDEFG"
    return book(
        Assumptions=[("Assumption", "Base", "Downside", "Live case"), ("Case in use (1 base, 2 downside)", None, None, 1), ("Rent per sqm ($)", 95, 85, "=CHOOSE($D$2,B3,C3)"), ("Rent growth", 0.025, 0.01, "=CHOOSE($D$2,B4,C4)"), ("Vacancy", 0.05, 0.12, "=CHOOSE($D$2,B5,C5)"),
                     ("Exit yield", 0.065, 0.075, "=CHOOSE($D$2,B6,C6)"), ("Area (sqm)", None, None, 42000), ("Operating costs, % of rent", None, None, 0.18), ("Purchase price ($000)", None, None, 46000), ("Loan ($000)", None, None, 25000), ("Loan rate", None, None, 0.06)],
        Cash=[("$000", "Year 0", "Year 1", "Year 2", "Year 3", "Year 4", "Year 5"), across("Gross rent", "={p}2*(1+Assumptions!$D$4)", c, [None], "=Assumptions!$D$3*Assumptions!$D$7/1000"), across("Vacancy loss", "=-{c}2*Assumptions!$D$5", c, [None]),
              across("Operating costs", "=-{c}2*Assumptions!$D$8", c, [None]), across("Net operating income", "=SUM({c}2:{c}4)", c, [None]), across("Interest", "=-Assumptions!$D$10*Assumptions!$D$11", c, [None]),
              ["Purchase and sale", "=-Assumptions!D9", 0, 0, 0, 0, "=G5/Assumptions!D6"], ["Loan drawn and repaid", "=Assumptions!D10", 0, 0, 0, 0, "=-Assumptions!D10"], ["Equity cash flow"] + [f"=SUM({k}5:{k}8)" for k in "BCDEFG"]],
        Returns=[("Measure", "Value"), ("Equity IRR", "=IRR(Cash!B9:G9)"), ("Equity multiple", "=SUM(Cash!C9:G9)/-Cash!B9"), ("Interest cover, year 1", "=Cash!C5/-Cash!C6"), ("Going-in yield", "=Cash!C5/Assumptions!D9")])


def solar():
    """A solar plant with a loan paid half-yearly, tested on its cover."""
    c = "CDEFGHIJ"
    per = ["H1 2027", "H2 2027", "H1 2028", "H2 2028", "H1 2029", "H2 2029", "H1 2030", "H2 2030"]
    return book(
        Inputs=[("Tariq Solar One, project inputs",), ("Input", "Value", "Unit", "Source"), ("Capacity", 60, "MW", "Design report"), ("Yield per half-year", 1050, "MWh per MW", "Energy study P50"), ("Tariff", 48, "$ per MWh", "Power contract"),
                ("Operating cost per half-year", 420, "$000", "O&M contract"), ("Cost inflation per half-year", 0.012, "%", "Contract"), ("Loan", 14000, "$000", "Facility agreement"), ("Interest rate", 0.066, "% a year", "Facility agreement"),
                ("Repayment per half-year", 1750, "$000", "Facility agreement"), ("Minimum DSCR", 1.15, "x", "Facility agreement"), ("Annual degradation, half-year share", 0.0025, "%", "Module warranty")],
        Debt_and_cash=[["$000", None, *per],
                       across("Generation (MWh)", "={p}2*(1-Inputs!$B$12)", c, [None], "=Inputs!B3*Inputs!B4"), across("Revenue", "={c}2*Inputs!$B$5/1000", c, [None]),
                       across("Operating costs", "={p}4*(1+Inputs!$B$7)", c, [None], "=Inputs!B6"), across("Cash flow available for debt service", "={c}3-{c}4", c, [None]),
                       across("Loan, start of period", "={p}8", c, [None], "=Inputs!B8"), across("Repayment", "=MIN({c}6,Inputs!$B$10)", c, [None]), across("Loan, end of period", "={c}6-{c}7", c, [None]),
                       across("Interest", "={c}6*Inputs!$B$9/2", c, [None]), across("Debt service", "={c}7+{c}9", c, [None]), across("DSCR", "={c}5/{c}10", c, [None]), across("Cash to equity", "={c}5-{c}10", c, [None])],
        Results=[("Measure", "Value", "Limit", "Status"), ("Lowest DSCR", "=MIN('Debt and cash'!C11:J11)", "=Inputs!B11", "=IF(B2>=C2,\"Pass\",\"Breach\")"), ("Average DSCR", "=AVERAGE('Debt and cash'!C11:J11)"),
                 ("Total cash to equity ($000)", "=SUM('Debt and cash'!C12:J12)"), ("Loan left at the end ($000)", "='Debt and cash'!J8")])


def merger():
    """Two listed food companies: is the deal accretive?"""
    return book(
        Deal=[("Assumption", "Value", "Unit"), ("Acquirer share price", 42, "$"), ("Acquirer shares", 210, "m"), ("Acquirer net income", 480, "$m"), ("Target net income", 95, "$m"), ("Purchase price of the equity", 1500, "$m"), ("Share of the price paid in stock", 0.4, "%"),
              ("Interest rate on new debt", 0.06, "%"), ("Tax rate", 0.24, "%"), ("Cost synergies before tax", 45, "$m")],
        Accretion=[("$m", "Without synergies", "With synergies"), ("Acquirer net income", "=Deal!$B$4", "=Deal!$B$4"), ("Target net income", "=Deal!$B$5", "=Deal!$B$5"), ("Synergies after tax", 0, "=Deal!B10*(1-Deal!B9)"),
                   ("Interest on new debt after tax", "=-Deal!$B$6*(1-Deal!$B$7)*Deal!$B$8*(1-Deal!$B$9)", "=-Deal!$B$6*(1-Deal!$B$7)*Deal!$B$8*(1-Deal!$B$9)"), ("Combined net income", "=SUM(B2:B5)", "=SUM(C2:C5)"),
                   ("New shares issued (m)", "=Deal!$B$6*Deal!$B$7/Deal!$B$2", "=Deal!$B$6*Deal!$B$7/Deal!$B$2"), ("Combined shares (m)", "=Deal!$B$3+B7", "=Deal!$B$3+C7"), ("Combined earnings per share ($)", "=B6/B8", "=C6/C8"),
                   ("Acquirer earnings per share ($)", "=Deal!$B$4/Deal!$B$3", "=Deal!$B$4/Deal!$B$3"), ("Accretion / (dilution)", "=B9/B10-1", "=C9/C10-1")])


def bank():
    """A small bank's income and capital, three years."""
    c = "CDE"
    return book(
        Assumptions=[("Driver", "Value", "Unit", "Source"), ("Loan growth", 0.08, "%", "Plan"), ("Yield on loans", 0.082, "%", "Last quarter"), ("Cost of deposits", 0.031, "%", "Last quarter"), ("Deposit growth", 0.07, "%", "Plan"), ("Loan losses, % of loans", 0.006, "%", "Five-year average"),
                     ("Operating cost growth", 0.04, "%", "Plan"), ("Tax rate", 0.21, "%", "Law"), ("Payout ratio", 0.35, "%", "Policy"), ("Risk weight", 0.72, "%", "Regulatory return")],
        Bank=[("$m", "2026A", "2027E", "2028E", "2029E", "Source"), ["Loans", 5200] + [f"={p}2*(1+Assumptions!$B$2)" for p in "BCD"] + ["Accounts"], ["Deposits", 5600] + [f"={p}3*(1+Assumptions!$B$5)" for p in "BCD"] + ["Accounts"],
              across("Interest income", "=AVERAGE({p}2:{c}2)*Assumptions!$B$3", c, [None]), across("Interest expense", "=AVERAGE({p}3:{c}3)*Assumptions!$B$4", c, [None]), across("Net interest income", "={c}4-{c}5", c, [None]),
              across("Loan losses", "={c}2*Assumptions!$B$6", c, [None]), ["Operating costs", 128] + [f"={p}8*(1+Assumptions!$B$7)" for p in "BCD"] + ["Accounts"], across("Profit before tax", "={c}6-{c}7-{c}8", c, [None]),
              across("Tax", "={c}9*Assumptions!$B$8", c, [None]), across("Net profit", "={c}9-{c}10", c, [None]), across("Dividends", "={c}11*Assumptions!$B$9", c, [None]), ["Equity", 610] + [f"={p}13+{k}11-{k}12" for p, k in zip("BCD", c)] + ["Accounts"],
              ["Risk-weighted assets"] + [f"={k}2*Assumptions!$B$10" for k in "BCDE"], ["Capital ratio"] + [f"={k}13/{k}14" for k in "BCDE"], across("Return on average equity", "={c}11/AVERAGE({p}13:{c}13)", c, [None]), across("Cost / income", "={c}8/{c}6", c, [None])])


def mine():
    """A copper mine from the first spend to the end of the ore, with a price deck."""
    c = "CDEFGH"
    return book(
        Inputs=[("Input", "Value", "Unit", "Source"), ("Payable copper", 38, "kt a year", "Feasibility study"), ("Unit cash cost", 4900, "$ per tonne", "Feasibility study"), ("Royalty rate", 0.04, "%", "Mining law"), ("Sustaining capex", 14, "$m a year", "Feasibility study"), ("Build cost", 330, "$m", "Feasibility study"),
                ("Tax rate", 0.27, "%", "Law"), ("Discount rate", 0.08, "%", "Company policy"), ("Closure cost", 25, "$m", "Closure plan"), ("Tax depreciation a year", 55, "$m", "Tax plan")],
        Mine_plan=[("$m", 2027, 2028, 2029, 2030, 2031, 2032, 2033), ["Copper price ($ per tonne)", None, 8600, 8800, 9000, 9000, 9000, 9000], across("Revenue", "=Inputs!$B$2*{c}2/1000", c, [None]), across("Royalty", "=-{c}3*Inputs!$B$4", c, [None]),
                   across("Cash costs", "=-Inputs!$B$2*Inputs!$B$3/1000", c, [None]), across("EBITDA", "=SUM({c}3:{c}5)", c, [None]), across("Tax", "=-MAX(0,{c}6-Inputs!$B$10)*Inputs!$B$7", c, [None]),
                   ["Capital spending", "=-Inputs!B6"] + ["=-Inputs!$B$5"] * 6, ["Closure", 0, 0, 0, 0, 0, 0, "=-Inputs!B9"], ["Free cash flow"] + [f"=SUM({k}6:{k}9)" for k in "BCDEFGH"], ["Year count", 0] + [f"={p}11+1" for p in "BCDEFG"],
                   ["Discount factor"] + [f"=1/(1+Inputs!$B$8)^{k}11" for k in "BCDEFGH"], ["Discounted cash flow"] + [f"={k}10*{k}12" for k in "BCDEFGH"], ["Cumulative cash flow", "=B10"] + [f"={p}14+{k}10" for p, k in zip("BCDEFG", c)]],
        Value=[("Measure", "Value"), ("NPV ($m)", "=SUM('Mine plan'!B13:H13)"), ("IRR", "=IRR('Mine plan'!B10:H10)"), ("NPV / build cost", "=B2/Inputs!B6"), ("Highest cash need ($m)", "=MIN('Mine plan'!B14:H14)")])


def fund():
    """A private equity fund's flows, its fees and what investors keep."""
    return book(
        Terms=[("Term", "Value"), ("Commitments ($m)", 250), ("Management fee", 0.02), ("Preferred return", 0.08), ("Carried interest", 0.2)],
        Flows=[("Year", "Capital called ($m)", "Of which fees ($m)", "Distributions ($m)", "Net cash flow ($m)", "Cumulative ($m)")]
        + [(y, call, "=Terms!$B$2*Terms!$B$3", dist, f"=D{r}-B{r}", f"={f'F{r - 1}+' if r > 2 else ''}E{r}") for r, (y, call, dist) in enumerate(((2021, 60, 0), (2022, 70, 0), (2023, 55, 20), (2024, 30, 75), (2025, 10, 140), (2026, 5, 165)), 2)]
        + [("Total", "=SUM(B2:B7)", "=SUM(C2:C7)", "=SUM(D2:D7)", "=SUM(E2:E7)", None)],
        Returns=[("Measure", "Value"), ("Net IRR", "=IRR(Flows!E2:E7)"), ("DPI", "=Flows!D8/Flows!B8"), ("Paid in, % of commitments", "=Flows!B8/Terms!B2"), ("Profit ($m)", "=Flows!D8-Flows!B8"), ("Carried interest at the full rate ($m)", "=MAX(0,B5)*Terms!B5")])


def wacc():
    """The cost of capital of a retailer from its listed peers."""
    peers = [("Marlow", 2400, 800, 1.12, 0.25), ("Tessel", 1750, 410, 0.98, 0.25), ("Orrin", 3900, 1500, 1.21, 0.22), ("Quill", 980, 150, 0.91, 0.19)]
    return book(
        Peers=[("Company", "Market cap ($m)", "Debt ($m)", "Levered beta", "Tax rate", "Debt / equity", "Unlevered beta")] + [(n, e, d, b, t, f"=C{r}/B{r}", f"=D{r}/(1+(1-E{r})*F{r})") for r, (n, e, d, b, t) in enumerate(peers, 2)]
        + [("Median", None, None, None, None, "=MEDIAN(F2:F5)", "=MEDIAN(G2:G5)")],
        WACC=[("Step", "Value", "Source"), ("Risk-free rate", 0.042, "Ten-year government bond"), ("Equity risk premium", 0.05, "Survey"), ("Relevered beta", "=Peers!G6*(1+(1-B5)*Peers!F6)", "From the peers"), ("Tax rate", 0.25, "Law"), ("Cost of equity", "=B2+B4*B3", None),
              ("Cost of debt before tax", 0.061, "Bank quote"), ("Cost of debt after tax", "=B7*(1-B5)", None), ("Debt share", "=Peers!F6/(1+Peers!F6)", None), ("Equity share", "=1-B9", None), ("WACC", "=B10*B6+B9*B8", None)],
        Grid=[("Value per share ($)", 0.01, 0.015, 0.02, 0.025)] + [(w, *[f"=(Base!$B$2*(1+{c}$1)/($A{r}-{c}$1)-Base!$B$3)/Base!$B$4" for c in "BCDE"]) for r, w in enumerate((0.08, 0.085, 0.09, 0.095), 2)],
        Base=[("Fact", "Value", "Source"), ("Free cash flow next year ($m)", 118, "Plan"), ("Net debt ($m)", 420, "Annual report"), ("Diluted shares (m)", 96, "Annual report")])


def budget_fr():
    """Budget d'un théâtre, réalisé contre prévu, avec la trésorerie."""
    lines = [("Billetterie", 420, 445), ("Subventions", 300, 300), ("Bar et boutique", 85, 78)]
    costs = [("Artistes", 310, 322), ("Personnel", 265, 262), ("Énergie et loyer", 120, 131)]
    rows = [("Milliers d'euros", "Budget", "Réalisé", "Écart", "Écart %")]
    for n, b, a in lines:
        r = len(rows) + 1
        rows.append((n, b, a, f"=C{r}-B{r}", f"=D{r}/B{r}"))
    rows.append(("Total des recettes", "=SUM(B2:B4)", "=SUM(C2:C4)", "=C5-B5", "=D5/B5"))
    for n, b, a in costs:
        r = len(rows) + 1
        rows.append((n, b, a, f"=C{r}-B{r}", f"=D{r}/B{r}"))
    rows += [("Total des dépenses", "=SUM(B6:B8)", "=SUM(C6:C8)", "=C9-B9", "=D9/B9"), ("Résultat", "=B5-B9", "=C5-C9", "=C10-B10", "=D10/B10")]
    return book(Budget=rows, Trésorerie=[("Milliers d'euros", "T1 2026", "T2 2026", "T3 2026", "T4 2026"), ("Trésorerie à l'ouverture", 60, "=B5", "=C5", "=D5"), ("Encaissements", 190, 175, 210, 248), ("Décaissements", 184, 181, 172, 178),
                                         ("Trésorerie à la clôture", "=B2+B3-B4", "=C2+C3-C4", "=D2+D3-D4", "=E2+E3-E4")])


def hotel_ar():
    """فندق: الإيرادات من الإشغال والسعر على أربع سنوات."""
    c = "BCDE"
    return book(
        الافتراضات=[("البند", "القيمة", "المصدر"), ("عدد الغرف", 180, "المخطط"), ("نسبة الإشغال", 0.68, "الدراسة"), ("سعر الغرفة لليلة", 520, "السوق"), ("نمو السعر", 0.03, "الدراسة"), ("إيرادات أخرى من إيرادات الغرف", 0.35, "الدراسة"), ("هامش التشغيل", 0.34, "المشغل"),
                    ("سعر الشراء", 140000, "العرض"), ("مضاعف الخروج", 9, "صفقات مماثلة")],
        النموذج=[("ألف ريال", 2027, 2028, 2029, 2030), ["إيرادات الغرف", "=الافتراضات!B2*365*الافتراضات!B3*الافتراضات!B4/1000"] + [f"={p}2*(1+الافتراضات!$B$5)" for p in "BCD"], ["إيرادات أخرى"] + [f"={k}2*الافتراضات!$B$6" for k in c],
                 ["إجمالي الإيرادات"] + [f"={k}2+{k}3" for k in c], ["الربح التشغيلي"] + [f"={k}4*الافتراضات!$B$7" for k in c]],
        العائد=[("ألف ريال", 2026, 2027, 2028, 2029, 2030), ("سعر الشراء", "=-الافتراضات!B8", 0, 0, 0, 0), ["الربح التشغيلي", 0] + [f"=النموذج!{k}5" for k in c], ["قيمة البيع", 0, 0, 0, 0, "=النموذج!E5*الافتراضات!B9"], ["التدفق النقدي"] + [f"=SUM({k}2:{k}4)" for k in "BCDEF"],
                ("معدل العائد الداخلي", "=IRR(B5:F5)")])


MODELS = {f.__name__: f for f in (lbo_fr, cash13, budget_rows, group, dcf_june, bonds, statements, loan_ar, captable, pricing, lending, realestate, solar, merger, bank, mine, fund, wacc, budget_fr, hotel_ar)}
FAULTS = {
    # lbo_fr
    "fr: tax added to profit": ("lbo_fr", [("Projections", f"{c}9", f"={c}7+{c}8") for c in "CDEFG"], ("Projections!C9",)),
    "fr: exit equity adds the debt": ("lbo_fr", [("Rendement", "B4", "=B2+B3")], ("Rendement!B4",)),
    "fr: exit year is not the last": ("lbo_fr", [("Projections", "E14", "=E12+E13")], ("Projections!E14",)),
    "fr: opening debt slips a year": ("lbo_fr", [("Projections", "F12", "=D14")], ("Projections!F12",)),
    "fr: sources miss the uses": ("lbo_fr", [("Emplois ressources", "B8", 14000)], ("Emplois ressources!B9", "Emplois ressources!B5")),
    "fr: cover upside down": ("lbo_fr", [("Projections", f"{c}16", f"={c}6/{c}3") for c in "CDEFG"], ("Projections!C16",)),
    # cash13
    "13w: total stops at week 12": ("cash13", [("Summary", "B2", "=SUM('Cash flow'!B3:M3)")], ("Summary!B2",)),
    "13w: a yearly rate in a week": ("cash13", [("Cash flow", f"{c}7", "=-Assumptions!$B$10*Assumptions!$B$9") for c in "BCDEFGHIJKLMN"], ("Cash flow!B7",)),
    "13w: rent left out of payments": ("cash13", [("Cash flow", f"{c}8", f"=SUM({c}4:{c}5)+{c}7") for c in "BCDEFGHIJKLMN"], ("Cash flow!", "Rent")),
    "13w: week 7 opens on the wrong week": ("cash13", [("Cash flow", "H2", "=F10")], ("Cash flow!H2",)),
    "13w: supplier payments added": ("cash13", [("Cash flow", "F9", "=F3-F8")], ("Cash flow!F9",)),
    # budget_rows
    "budget: one variance turned round": ("budget_rows", [("Months", "D5", "=C5-B5")], ("Months!D5",)),
    "budget: variance on the actual": ("budget_rows", [("Months", f"E{r}", f"=D{r}/B{r}") for r in range(3, 10)], ("Months!E3",)),
    "budget: total misses December": ("budget_rows", [("Months", "B9", "=SUM(B3:B7)")], ("Months!B9",)),
    "budget: a month typed over": ("budget_rows", [("Months", "H6", 470)], ("Months!H6",)),
    "budget: a figure stored as text": ("budget_rows", [("Months", "F5", "411")], ("Months!F5",)),
    # group
    "group: total leaves out America": ("group", [("Group", "E2", "=SUM(B2:C2)")], ("Group!E2",)),
    "group: Europe at the closing rate": ("group", [("Group", "C2", "=Europe!C2*Rates!$C$5")], ("Group!C2",)),
    "group: net debt adds the cash": ("group", [("Group", f"{c}9", f"={c}6+{c}5") for c in "BCDEFG"], ("Group!B9",)),
    # dcf_june
    "dcf: capex added back": ("dcf_june", [("Cash flows", f"I{r}", f"=E{r}-F{r}+D{r}+G{r}-H{r}") for r in range(2, 7)], ("Cash flows!I2",)),
    "dcf: terminal value not discounted": ("dcf_june", [("Value", "B5", "=B2+B3")], ("Value!B5",)),
    "dcf: terminal value from year four": ("dcf_june", [("Value", "B3", "='Cash flows'!I5*(1+Drivers!C11)/(Drivers!C10-Drivers!C11)")], ("Value!B3",)),
    "dcf: terminal growth forgotten": ("dcf_june", [("Value", "B3", "='Cash flows'!I6/(Drivers!C10-Drivers!C11)")], ("Value!B3",)),
    "dcf: per share from the enterprise value": ("dcf_june", [("Value", "B8", "=B5/Drivers!C13")], ("Value!B8",)),
    "dcf: growth above the WACC": ("dcf_june", [("Drivers", "C11", 0.1)], ("Value!B3", "Drivers!C11")),
    "dcf: net debt in thousands": ("dcf_june", [("Drivers", "C12", 310000)], ("Drivers!C12",)),
    "dcf: tax on EBITDA": ("dcf_june", [("Cash flows", f"F{r}", f"=C{r}*Drivers!$C$7") for r in range(2, 7)], ("Cash flows!F2",)),
    "dcf: margin solved backwards": ("dcf_june", [("Drivers", "C5", 0.2030892165)], ("Drivers!C5",)),
    # bonds
    "bond: factor turned round": ("bonds", [("Bond flows", f"E{k + 1}", f"=(1+Bond!$B$4)^{k}") for k in range(1, 6)], ("Bond flows!",)),
    "bond: weights do not sum to one": ("bonds", [("Portfolio", f"C{k}", w) for k, w in ((2, 0.4), (3, 0.3), (4, 0.25), (5, 0.15))], ("Portfolio!C5", "115%")),
    "bond: larger shock, smaller loss": ("bonds", [("Stress", "B3", "=-Portfolio!B6*Portfolio!E6*0.005")], ("Stress!B3",)),
    # statements
    "3s: receivables growth added": ("statements", [("Statements", f"{c}29", f"={c}26+{c}27+{c}28") for c in "CDE"], ("Statements!C29",)),
    "3s: depreciation raises the assets": ("statements", [("Statements", f"{c}17", f"={p}17+{c}30+{c}7") for p, c in zip("BCD", "CDE")], ("Statements!C17", "Statements!C24")),
    "3s: interest left out": ("statements", [("Statements", f"{c}10", f"={c}8") for c in "BCDE"], ("Statements!", "Interest")),
    "3s: balance checked against itself": ("statements", [("Checks", f"{c}2", f"=ABS(Statements!{c}18-Statements!{c}18)<0.1") for c in "BCDE"], ("Checks!B2",)),
    "3s: days of another line": ("statements", [("Statements", "D16", "=D3*Inputs!$B$8/365")], ("Statements!D16",)),
    # loan_ar
    "ar: a yearly rate in a quarter": ("loan_ar", [("الجدول", f"{c}6", f"={c}5*المدخلات!$B$3") for c in "BCDEFGHI"], ("الجدول!B6",)),
    "ar: rents do not fall": ("loan_ar", [("السيناريوهات", "C2", "=B2")], ("السيناريوهات!C2",)),
    "ar: rents fall by half as much": ("loan_ar", [("السيناريوهات", "C2", "=B2*(1-0.1)")], ("السيناريوهات!C2",)),
    "ar: interest on the first balance": ("loan_ar", [("الجدول", f"{c}6", "=المدخلات!$B$2*المدخلات!$B$3/4") for c in "BCDEFGHI"], ("الجدول!C6",)),
    "ar: cover on interest alone": ("loan_ar", [("الجدول", f"{c}10", f"={c}4/{c}6") for c in "BCDEFGHI"], ("الجدول!B10",)),
    "ar: the limit the wrong way round": ("loan_ar", [("الاختبارات", "B3", "=IF(MAX(الجدول!B11:I11)>=المدخلات!B8,\"ملتزم\",\"مخالف\")")], ("الاختبارات!B3",)),
    # captable
    "cap: share of the value before": ("captable", [("Round", "B5", "=B3/B2")], ("Round!B5",)),
    "cap: the round counted as cash": ("captable", [("Round", "A3", "New investment (term sheet, not closed)"), ("Round", "A12", "Cash in the bank"), ("Round", "B12", "=B9+B3")], ("Round!B12",)),
    "cap: proceeds paid twice": ("captable", [("Exit", f"{c}5", f"=MIN({c}2,Claims!$B$3)") for c in "BCD"], ("Exit!B5",)),
    "cap: probabilities 110%": ("captable", [("Exit", "D7", 0.3)], ("Exit!D7", "110%")),
    "cap: churn added": ("captable", [("Users", "C2", "=B2*(1+C4+C5)"), ("Users", "D2", "=C2*(1+D4+D5)")], ("Users!C2", "Users!C6")),
    # pricing
    "price: volume rises with the price": ("pricing", [("Options", "D4", "=Base!$B$3*(1-D2*Base!$B$6)")], ("Options!D4",)),
    "price: margin on cost": ("pricing", [("Options", f"{c}10", f"={c}9/{c}6") for c in "BCDE"], ("Options!B10",)),
    # lending
    "book: one loan's interest on another rate": ("lending", [("Book", "D5", "=B5*C4")], ("Book!D5",)),
    "book: total misses the last loan": ("lending", [("Book", "B8", "=SUM(B2:B6)")], ("Book!B8",)),
    "book: longer delay recovers more": ("lending", [("Recovery", "D2", 58)], ("Recovery!D6", "Recovery!D7", "Delay of 12 months")),
    "book: breach read as a pass": ("lending", [("Tests", "D2", "=IF(B2>=C2,\"Pass\",\"Breach\")")], ("Tests!D2",)),
    # realestate
    "re: vacancy adds rent": ("realestate", [("Cash", f"{c}3", f"={c}2*Assumptions!$D$5") for c in "CDEFG"], ("Cash!C3", "Cash!C5")),
    "re: sale divided wrong": ("realestate", [("Cash", "G7", "=G5*Assumptions!D6*250")], ("Cash!G7", "Returns!B2")),
    "re: downside better than base": ("realestate", [("Assumptions", "C3", 105)], ("Assumptions!C3",)),
    "re: rate typed as 6": ("realestate", [("Assumptions", "D11", 6)], ("Assumptions!D11",)),
    # solar
    "solar: a year's interest each half-year": ("solar", [("Debt and cash", f"{c}9", f"={c}6*Inputs!$B$9") for c in "CDEFGHIJ"], ("Debt and cash!C9",)),
    "solar: cover ignores the repayment": ("solar", [("Debt and cash", f"{c}11", f"={c}5/{c}9") for c in "CDEFGHIJ"], ("Debt and cash!C11",)),
    "solar: operating costs added": ("solar", [("Debt and cash", f"{c}5", f"={c}3+{c}4") for c in "CDEFGHIJ"], ("Debt and cash!C5",)),
    "solar: lowest cover misses two periods": ("solar", [("Results", "B2", "=MIN('Debt and cash'!C11:H11)")], ("Results!B2",)),
    "solar: limit compared the wrong way": ("solar", [("Results", "D2", "=IF(B2<=C2,\"Pass\",\"Breach\")")], ("Results!D2",)),
    "solar: a half-year typed over": ("solar", [("Debt and cash", "F3", 3100)], ("Debt and cash!F3", "'Revenue' on Debt and cash")),
    # merger
    "merger: shares divided by the wrong price": ("merger", [("Accretion", "C9", "=C6/Deal!$B$3")], ("Accretion!C9",)),
    "merger: interest raises the profit": ("merger", [("Accretion", c + "5", "=Deal!$B$6*(1-Deal!$B$7)*Deal!$B$8*(1-Deal!$B$9)") for c in "BC"], ("Accretion!B5", "Accretion!B6")),
    "merger: synergies left out of the sum": ("merger", [("Accretion", "C6", "=C2+C3+C5")], ("Accretion!C6",)),
    # bank
    "bank: deposit cost added to income": ("bank", [("Bank", f"{c}6", f"={c}4+{c}5") for c in "CDE"], ("Bank!C6",)),
    "bank: dividends never leave the equity": ("bank", [("Bank", f"{c}13", f"={p}13+{c}11") for p, c in zip("BCD", "CDE")], ("Bank!C13", "Dividends")),
    "bank: loan losses left out": ("bank", [("Bank", f"{c}9", f"={c}6-{c}8") for c in "CDE"], ("Bank!C9", "Bank!E9", "Loan losses")),
    "bank: one year on another growth": ("bank", [("Bank", "D3", "=C3*(1+Assumptions!$B$2)")], ("Bank!D3",)),
    # mine
    "mine: NPV misses the build": ("mine", [("Value", "B2", "=SUM('Mine plan'!C13:H13)")], ("Value!B2",)),
    "mine: royalty adds money": ("mine", [("Mine plan", f"{c}4", f"={c}3*Inputs!$B$4") for c in "CDEFGH"], ("Mine plan!C4", "Mine plan!C6")),
    "mine: price in one year in cents": ("mine", [("Mine plan", "E2", 900000)], ("Mine plan!E2",)),
    "mine: closure never counted": ("mine", [("Mine plan", f"{c}10", f"=SUM({c}6:{c}8)") for c in "BCDEFGH"], ("Mine plan!", "Closure")),
    "mine: discount factor rises": ("mine", [("Mine plan", f"{c}12", f"=(1+Inputs!$B$8)^{c}11") for c in "BCDEFGH"], ("Mine plan!",)),
    # fund
    "fund: DPI adds what was paid in": ("fund", [("Returns", "B3", "=Flows!D8+Flows!B8")], ("Returns!B3",)),
    "fund: profit adds what was paid in": ("fund", [("Returns", "B5", "=Flows!D8+Flows!B8")], ("Returns!B5",)),
    "fund: IRR stops a year early": ("fund", [("Returns", "B2", "=IRR(Flows!E2:E6)")], ("Returns!B2",)),
    "fund: one year's flow turned round": ("fund", [("Flows", "E5", "=B5-D5")], ("Flows!E5",)),
    # wacc
    "wacc: debt and equity shares swapped": ("wacc", [("WACC", "B11", "=B9*B6+B10*B8")], ("WACC!B11",)),
    "wacc: tax raises the cost of debt": ("wacc", [("WACC", "B8", "=B7*(1+B5)")], ("WACC!B8",)),
    "wacc: one peer unlevered twice": ("wacc", [("Peers", "G4", "=D4/(1+(1-E4)*F3)")], ("Peers!G4",)),
    "wacc: grid adds the growth": ("wacc", [("Grid", f"{c}{r}", f"=(Base!$B$2*(1-{c}$1)/($A{r}+{c}$1)-Base!$B$3)/Base!$B$4") for c in "BCDE" for r in range(2, 6)], ("Grid!B2",)),
    # budget_fr
    "fr budget: one line on the actual": ("budget_fr", [("Budget", "E7", "=D7/C7")], ("Budget!E7",)),
    "fr budget: spending total misses a line": ("budget_fr", [("Budget", "C9", "=SUM(C6:C7)")], ("Budget!C9",)),
    "fr budget: result adds the spending": ("budget_fr", [("Budget", "C10", "=C5+C9"), ("Budget", "B10", "=B5+B9")], ("Budget!B10",)),
    "fr cash: payments added": ("budget_fr", [("Trésorerie", f"{c}5", f"={c}2+{c}3+{c}4") for c in "BCDE"], ("Trésorerie!B5",)),
    # hotel_ar
    "ar hotel: occupancy typed as 68": ("hotel_ar", [("الافتراضات", "B3", 68)], ("الافتراضات!B3",)),
    "ar hotel: total counts the rooms alone": ("hotel_ar", [("النموذج", f"{c}4", f"={c}2") for c in "BCDE"], ("النموذج!", "إيرادات أخرى")),
    "ar hotel: the return leaves out the sale": ("hotel_ar", [("العائد", f"{c}5", f"=SUM({c}2:{c}3)") for c in "BCDEF"], ("العائد!",)),
}


def plant(name: str) -> Workbook:
    model, cells, _ = FAULTS[name]
    wb = MODELS[model]()
    for sheet, ref, value in cells:
        wb[sheet][ref] = value
    return wb


if __name__ == "__main__":
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    sys.path.insert(0, ".")
    from meshpool_harness import office_finish as O

    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    jobs = [(m, "", MODELS[m]()) for m in MODELS] + [(FAULTS[f][0], f, plant(f)) for f in FAULTS]
    for n, (_, _, wb) in enumerate(jobs):
        wb.save(root / f"Model_{n:02d}.xlsx")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"), *map(str, sorted(root.glob("*.xlsx")))], capture_output=True, check=True)
    from openpyxl import load_workbook

    from engines.sheets import shake
    from engines.sheets.graph import Book

    good, noise, caught, asked = {}, 0, 0, 0
    for n, (m, f, _) in enumerate(jobs):
        r = O.check_file(root / "calc", f"Model_{n:02d}.xlsx", render=False, request="Build the model")
        said = [x["message"] for x in r["fails"] if x["scope"] == "content"]
        if r["error"] or r["unchecked"]:
            print("NOT CHECKED", m, f, r["error"], r["unchecked"])
        if not f:
            good[m] = set(said)
            noise += len(said)
            print("good" if not said else "NOISE", "|", m, *said, sep="\n    " if said else " ")
            continue
        hit = any(w in x for x in said if x not in good[m] for w in FAULTS[f][2])
        caught += hit
        if not hit:                                                # what the formulas can't prove goes to the second reader as a question
            p = root / "calc" / f"Model_{n:02d}.xlsx"
            ask = any(w in q["message"] for q in shake.questions(Book(load_workbook(p), load_workbook(p, data_only=True))) for w in FAULTS[f][2])
            asked += ask
            print("asked " if ask else "MISSED", "|", f)
            continue
        print("caught |", f)
    print(f"proven {caught} of {len(FAULTS)}, put to the reader as a question {asked}, complaints about {len(MODELS)} good models: {noise}")
