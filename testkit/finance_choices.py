"""Good finance models with a choice in them that somebody else would make differently: mid-year discounting, interest on the average balance, a loss
that is not carried, a part year, fees outside the return. None is a fault, so none may be called one; a question with both values is fair.

Invented companies. MODELS: {name: builder}. refigured(wb): the same workbook with other typed figures, each row moved by one factor."""
import random

from finance_models import across, book


def midyear_ferry():
    """A ferry line valued on flows in the middle of each year; the end value is brought back from the middle of the last year too."""
    c = "CDEFG"
    return book(
        Inputs=[("Assumption", "Value", "Source"), ("Fares in 2026 (€m)", 84, "2026 accounts"), ("Growth of fares", 0.035, "Port authority"), ("Operating margin", 0.24, "2026 accounts"), ("Tax rate", 0.25, "Law"), ("Investment above depreciation, share of fares", 0.04, "Fleet plan"),
                ("Discount rate", 0.085, "Three listed ferry lines"), ("Growth after 2031", 0.015, "Assumption"), ("Net debt (€m)", 46, "2026 accounts")],
        Forecast=[("€m", 2026, 2027, 2028, 2029, 2030, 2031), ["Fares", "=Inputs!B2"] + [f"={p}2*(1+Inputs!$B$3)" for p in "BCDEF"], across("Operating profit", "={c}2*Inputs!$B$4", c, [None]), across("Tax", "=-{c}3*Inputs!$B$5", c, [None]),
                  across("Investment above depreciation", "=-{c}2*Inputs!$B$6", c, [None]), across("Free cash flow", "=SUM({c}3:{c}5)", c, [None]), ["Years to the flow", None, 0.5] + [f"={p}7+1" for p in "CDEF"], across("Discount factor", "=1/(1+Inputs!$B$7)^{c}7", c, [None]),
                  across("Present value", "={c}6*{c}8", c, [None])],
        Value=[("€m", "Value"), ("Flows 2027 to 2031", "=SUM(Forecast!C9:G9)"), ("Value after 2031", "=Forecast!G6*(1+Inputs!B8)/(Inputs!B7-Inputs!B8)"), ("Value after 2031, today", "=B3*Forecast!G8"), ("Enterprise value", "=B2+B4"), ("Equity value", "=B5-Inputs!B9")])


def average_loan():
    """A brewery's loan: interest on the average of the opening and the closing balance."""
    c = "CDEFG"
    return book(
        Terms=[("Term", "Value", "Source"), ("Loan drawn (£000)", 5400, "Facility letter"), ("Interest rate", 0.074, "Facility letter"), ("Repayment a year (£000)", 720, "Facility letter"), ("EBITDA 2027 (£000)", 2100, "Budget"), ("Growth of EBITDA", 0.04, "Plan"),
               ("Tax and investment, share of EBITDA", 0.35, "2026 accounts"), ("Lowest cover allowed (x)", 1.1, "Facility letter")],
        Debt=[("£000", 2026, 2027, 2028, 2029, 2030, 2031), across("Opening balance", "={p}4", c, [None]), across("Repayment", "=Terms!$B$4", c, [None]), across("Closing balance", "={c}2-{c}3", c, ["=Terms!B2"]), across("Interest", "=AVERAGE({c}2,{c}4)*Terms!$B$3", c, [None]),
              across("EBITDA", "={p}6*(1+Terms!$B$6)", c, [None], "=Terms!B5"), across("Cash for the bank", "={c}6*(1-Terms!$B$7)", c, [None]), across("Cover (x)", "={c}7/({c}3+{c}5)", c, [None])],
        Results=[("Result", "Value"), ("Lowest cover (x)", "=MIN(Debt!C8:G8)"), ("Cover holds", "=IF(B2>=Terms!B8,\"Yes\",\"No\")"), ("Interest over the term (£000)", "=SUM(Debt!C5:G5)"), ("Balance at the end (£000)", "=Debt!G4")])


def losses_dropped():
    """A start-up in batteries: tax is paid in a year with a profit, and earlier losses do not lower it."""
    c = "BCDEF"
    return book(
        Assumptions=[("Assumption", "Value", "Source"), ("Packs sold in 2027 (000)", 14, "Letters of intent"), ("Growth in packs", 0.55, "Plan"), ("Price of a pack ($)", 310, "Price list"), ("Cost of a pack ($)", 205, "Supplier quotes"), ("Fixed costs 2027 ($000)", 2600, "Hiring plan"),
                     ("Growth of fixed costs", 0.08, "Hiring plan"), ("Tax rate", 0.21, "Law"), ("Discount rate", 0.16, "Investors")],
        Plan=[("$000", 2027, 2028, 2029, 2030, 2031), ["Packs sold (000)", "=Assumptions!B2"] + [f"={p}2*(1+Assumptions!$B$3)" for p in "BCDE"], across("Revenue", "={c}2*Assumptions!$B$4", c), across("Cost of packs", "={c}2*Assumptions!$B$5", c),
              ["Fixed costs", "=Assumptions!B6"] + [f"={p}5*(1+Assumptions!$B$7)" for p in "BCDE"], across("Profit before tax", "={c}3-{c}4-{c}5", c), across("Tax", "=MAX(0,{c}6)*Assumptions!$B$8", c), across("Profit after tax", "={c}6-{c}7", c)],
        Value=[("Result", "$000"), ("Present value of the profits", "=NPV(Assumptions!B9,Plan!B8:F8)"), ("Tax over the plan", "=SUM(Plan!B7:F7)"), ("Profit after tax in 2031", "=Plan!F8")])


def pertes_reportees():
    """Un atelier de vélos : les pertes sont reportées et diminuent l'impôt des années suivantes."""
    c = "CDEFG"
    return book(
        Hypothèses=[("Hypothèse", "Valeur", "Source"), ("Chiffre d'affaires 2027 (k€)", 1900, "Carnet de commandes"), ("Croissance", 0.22, "Plan"), ("Marge brute", 0.42, "Devis fournisseurs"), ("Frais fixes 2027 (k€)", 1050, "Budget"), ("Hausse des frais fixes", 0.05, "Budget"), ("Impôt", 0.25, "Loi"),
                    ("Taux d'actualisation", 0.11, "Investisseurs")],
        Plan=[("k€", 2026, 2027, 2028, 2029, 2030, 2031), across("Chiffre d'affaires", "={p}2*(1+Hypothèses!$B$3)", c, [None], "=Hypothèses!B2"), across("Marge brute", "={c}2*Hypothèses!$B$4", c, [None]), across("Frais fixes", "={p}4*(1+Hypothèses!$B$6)", c, [None], "=Hypothèses!B5"),
              across("Résultat avant impôt", "={c}3-{c}4", c, [None]), across("Pertes utilisées", "=MIN({p}7,MAX(0,{c}5))", c, [None]), across("Pertes à reporter", "={p}7+MAX(0,-{c}5)-{c}6", c, [0]), across("Impôt", "=(MAX(0,{c}5)-{c}6)*Hypothèses!$B$7", c, [None]),
              across("Résultat net", "={c}5-{c}8", c, [None])],
        Valeur=[("Résultat", "k€"), ("Valeur actuelle des résultats", "=NPV(Hypothèses!B8,Plan!C9:G9)"), ("Impôt sur la période", "=SUM(Plan!C8:G8)"), ("Pertes encore à reporter", "=Plan!G7")])


def part_year():
    """A dental group buys a clinic chain on 1 April 2027: nine months of its profit in the first year."""
    c = "BCDE"
    return book(
        Deal=[("Input", "Value", "Source"), ("Clinics' operating profit in a full year ($000)", 3200, "Vendor report"), ("Growth", 0.05, "Plan"), ("Months owned in 2027", 9, "Closing on 1 April"), ("Group profit 2027 ($000)", 11800, "Budget"), ("Growth of the group", 0.04, "Budget"), ("Price paid ($000)", 25600, "Offer"),
              ("Interest on the price", 0.062, "Bank"), ("Tax rate", 0.24, "Law"), ("Shares (000)", 4000, "Register")],
        Group=[("$000", 2027, 2028, 2029, 2030), ["Group before the deal", "=Deal!B5"] + [f"={p}2*(1+Deal!$B$6)" for p in "BCD"], ["Clinics, months owned", "=Deal!B2*Deal!B4/12", "=Deal!B2*(1+Deal!B3)"] + [f"={p}3*(1+Deal!$B$3)" for p in "CD"],
               ["Interest on the price", "=-Deal!B7*Deal!B8*Deal!B4/12"] + ["=-Deal!$B$7*Deal!$B$8"] * 3, across("Profit before tax", "=SUM({c}2:{c}4)", c), across("Tax", "=-{c}5*Deal!$B$9", c), across("Profit after tax", "={c}5+{c}6", c),
               across("Earnings per share ($)", "={c}7/Deal!$B$10", c), across("Without the deal ($)", "={c}2*(1-Deal!$B$9)/Deal!$B$10", c), across("Change through the deal", "={c}8/{c}9-1", c)],
        Summary=[("Result", "Value"), ("Change in earnings per share, 2027", "=Group!B10"), ("Change in earnings per share, 2030", "=Group!E10"), ("Return on the price in 2028", "=Group!C3*(1-Deal!B9)/Deal!B7")])


def fees_beside():
    """A buyout of a packaging maker: the fees of the deal are shown and stand outside the return on the shares."""
    c = "CDEFG"
    return book(
        Deal=[("Input", "Value", "Source"), ("EBITDA 2026 ($m)", 31, "2026 accounts"), ("Purchase multiple (x)", 7.5, "Offer"), ("Debt ($m)", 120, "Term sheet"), ("Fees of the deal ($m)", 6.5, "Adviser letters"), ("Growth of EBITDA", 0.06, "Plan"), ("Cash for debt, share of EBITDA", 0.38, "2026 accounts"), ("Exit multiple (x)", 7.5, "As at purchase"),
              ("Interest rate", 0.08, "Term sheet")],
        Plan=[("$m", 2026, 2027, 2028, 2029, 2030, 2031), ["EBITDA", "=Deal!B2"] + [f"={p}2*(1+Deal!$B$6)" for p in "BCDEF"], across("Interest", "={p}5*Deal!$B$9", c, [None]), across("Debt repaid", "=MAX(0,{c}2*Deal!$B$7-{c}3)", c, [None]), ["Debt at the end", "=Deal!B4"] + [f"={p}5-{k}4" for p, k in zip("BCDEF", c)]],
        Returns=[("$m", "Value"), ("Purchase price", "=Deal!B2*Deal!B3"), ("Paid for the shares", "=B2-Deal!B4"), ("Fees of the deal", "=Deal!B5"), ("Equity value 2031", "=Plan!G2*Deal!B8-Plan!G5"), ("Money multiple on the shares (x)", "=B5/B3"), ("Return a year on the shares", "=B6^(1/5)-1"), ("Fees, share of the price", "=B4/B2")])


def simple_note():
    """A shareholder's loan to a school: the interest of each year runs on the amount lent, and all is paid at the end."""
    c = "CDEFG"
    return book(
        Inputs=[("Input", "Value", "Source"), ("Amount lent ($000)", 1500, "Loan agreement"), ("Interest rate", 0.09, "Loan agreement"), ("School fees 2027 ($000)", 4200, "Enrolment list"), ("Growth of fees", 0.05, "Plan"), ("Costs, share of fees", 0.86, "2026 accounts"), ("Opening cash ($000)", 310, "Bank statement")],
        Loan=[("$000", 2026, 2027, 2028, 2029, 2030, 2031), across("Interest of the year", "=$B$4*Inputs!$B$3", c, [None]), across("Interest owed", "={p}3+{c}2", c, [0]), ["Amount lent", "=Inputs!B2"] + [f"={p}4" for p in "BCDEF"], ["Owed to the shareholder"] + [f"={k}3+{k}4" for k in "BCDEFG"]],
        School=[("$000", 2026, 2027, 2028, 2029, 2030, 2031), across("Fees", "={p}2*(1+Inputs!$B$5)", c, [None], "=Inputs!B4"), across("Costs", "={c}2*Inputs!$B$6", c, [None]), across("Surplus", "={c}2-{c}3", c, [None]), ["Cash", "=Inputs!B7"] + [f"={p}5+{k}4" for p, k in zip("BCDEF", c)]],
        Result=[("Result", "$000"), ("Owed at the end of 2031", "=Loan!G5"), ("Cash at the end of 2031", "=School!G5"), ("Cash left after the loan is paid", "=B3-B2"), ("Cash, times what is owed (x)", "=B3/B2")])


def contract_ends():
    """A bus operator: the city contract ends in June 2030, so that year has six months of it and 2031 none; the first year starts from the order."""
    c = "BCDEF"
    return book(
        Inputs=[("Input", "Value", "Source"), ("City contract, a year ($000)", 5200, "Contract, ends 30 June 2030"), ("Rise of the contract price", 0.02, "Contract"), ("School lines 2027 ($000)", 1900, "Orders in hand"), ("Growth of the school lines", 0.06, "Plan"), ("Fuel and wages, share of revenue", 0.71, "2026 accounts"), ("Depot rent ($000)", 640, "Lease"),
                ("Discount rate", 0.1, "Bank"), ("Months of the contract in 2030", 6, "Contract")],
        Plan=[("$000", 2027, 2028, 2029, 2030, 2031), ["City contract", "=Inputs!B2", "=B2*(1+Inputs!$B$3)", "=C2*(1+Inputs!$B$3)", "=D2*(1+Inputs!$B$3)*Inputs!B9/12", 0], ["School lines", "=Inputs!B4"] + [f"={p}3*(1+Inputs!$B$5)" for p in "BCDE"], across("Revenue", "={c}2+{c}3", c),
              across("Fuel and wages", "=-{c}4*Inputs!$B$6", c), across("Depot rent", "=-Inputs!$B$7", c), across("Operating profit", "=SUM({c}4:{c}6)", c), across("Margin", "={c}7/{c}4", c)],
        Result=[("Result", "$000"), ("Present value of the profits", "=NPV(Inputs!B8,Plan!B7:F7)"), ("Operating profit over five years", "=SUM(Plan!B7:F7)"), ("Lowest year", "=MIN(Plan!B7:F7)"), ("City contract, share of revenue 2027", "=Plan!B2/Plan!B4")])


def next_year_exit():
    """فندق صغير: قيمة البيع على ربح السنة التالية للبيع، كما يحسبها المشترون."""
    c = "CDEFG"
    return book(
        المدخلات=[("البند", "القيمة", "المصدر"), ("الربح التشغيلي 2027 (ألف درهم)", 7400, "الموازنة"), ("نمو الربح", 0.04, "الدراسة"), ("سعر الشراء (ألف درهم)", 82000, "العرض"), ("عائد البيع", 0.085, "صفقات مماثلة"), ("تكلفة البيع", 0.015, "الوسيط"), ("معدل الخصم", 0.1, "المستثمر")],
        النموذج=[("ألف درهم", 2026, 2027, 2028, 2029, 2030, 2031), across("الربح التشغيلي", "={p}2*(1+المدخلات!$B$3)", c, [None], "=المدخلات!B2"), ["سعر الشراء", "=-المدخلات!B4"], ["قيمة البيع", None, None, None, None, None, "=G2*(1+المدخلات!B3)/المدخلات!B5"], ["تكلفة البيع", None, None, None, None, None, "=-G4*المدخلات!B6"],
                 ["التدفق النقدي"] + [f"=SUM({k}2:{k}5)" for k in "BCDEFG"], ["معامل الخصم", 1] + [f"={p}7/(1+المدخلات!$B$7)" for p in "BCDEF"], ["القيمة الحالية"] + [f"={k}6*{k}7" for k in "BCDEFG"]],
        النتيجة=[("النتيجة", "القيمة"), ("صافي القيمة الحالية (ألف درهم)", "=SUM(النموذج!B8:G8)"), ("معدل العائد الداخلي", "=IRR(النموذج!B6:G6)"), ("مضاعف المال", "=SUM(النموذج!C6:G6)/-النموذج!B6")])


def half_year_assets():
    """A printer buys machines each year; each is written down for half a year in the year it is bought."""
    c = "BCDEF"
    return book(
        Inputs=[("Input", "Value", "Source"), ("Machines bought a year (€000)", 900, "Investment plan"), ("Life of a machine (years)", 10, "Asset register"), ("Machines at the start, book value (€000)", 4100, "Asset register"), ("Depreciation of these a year (€000)", 520, "Asset register"), ("Sales 2027 (€000)", 14800, "Orders"),
                ("Growth of sales", 0.03, "Plan"), ("Margin before depreciation", 0.17, "2026 accounts"), ("Tax rate", 0.25, "Law")],
        Assets=[("€000", 2027, 2028, 2029, 2030, 2031), ["Opening book value", "=Inputs!B4"] + [f"={p}6" for p in "BCDE"], across("Bought", "=Inputs!$B$2", c), across("Depreciation, machines at the start", "=Inputs!$B$5", c),
                ["Depreciation, new machines", "=B3/Inputs!$B$3/2"] + [f"=(SUM($B$3:{p}3)+{k}3/2)/Inputs!$B$3" for p, k in zip("BCDE", "CDEF")], across("Closing book value", "={c}2+{c}3-{c}4-{c}5", c)],
        Profit=[("€000", 2027, 2028, 2029, 2030, 2031), ["Sales", "=Inputs!B6"] + [f"={p}2*(1+Inputs!$B$7)" for p in "BCDE"], across("Profit before depreciation", "={c}2*Inputs!$B$8", c), across("Depreciation", "=Assets!{c}4+Assets!{c}5", c), across("Operating profit", "={c}3-{c}4", c),
                across("Tax", "={c}5*Inputs!$B$9", c), across("Profit after tax", "={c}5-{c}6", c)],
        Result=[("Result", "€000"), ("Profit after tax over five years", "=SUM(Profit!B7:F7)"), ("Book value at the end of 2031", "=Assets!F6"), ("Return on book value 2031", "=Profit!F7/Assets!F6")])


MODELS = {f.__name__: f for f in (midyear_ferry, average_loan, losses_dropped, pertes_reportees, part_year, fees_beside, simple_note, contract_ends, next_year_exit, half_year_assets)}


def refigured(wb, seed: int, keep=lambda sheet, row: False):
    """Other typed figures: {(sheet, row): factor}. A row moves by one factor, so cases keep their order; years, counts, texts and dates stay."""
    rnd, out = random.Random(seed), {}
    for ws in wb:
        for row in ws.iter_rows():
            figures = [c for c in row if type(c.value) in (int, float) and c.value]
            words = " ".join(str(c.value) for c in row if isinstance(c.value, str) and not c.value.startswith("="))
            if not figures or row[0].row == 1 or keep(ws.title, row[0].row) or any(1990 <= c.value <= 2100 for c in figures) or any(str(c.value) in words for c in figures) \
                    or all(isinstance(c.value, int) and abs(c.value) < 32 or c.value in (90, 360, 365) for c in figures):
                continue
            k = out[ws.title, row[0].row] = rnd.choice((0.88, 0.92, 1.06, 1.1, 1.14))
            for c in figures:
                c.value = moved(c.value, k)
    return out


def moved(v, k: float):
    """A typed figure times k, as round as it was."""
    if isinstance(v, int):
        step = 10 ** max(0, len(str(abs(v))) - 2)
        return round(v * k / step) * step
    places = len(f"{v:.6f}".rstrip("0").partition(".")[2])
    return round(v * k, places) if round(v * k, places) != v else round(v * k, places + 1)
