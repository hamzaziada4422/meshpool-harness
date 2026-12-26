"""Practice for the second reading (testkit/second_reading.py): formulas that calculate, copy cleanly and work out the wrong idea, planted in the
good models of finance_models.py and two more; and good models with an unusual convention that is written in them. Invented companies.

FAULTS: {name: (model, cells to change, the cell that is wrong)}; RIGHT: {name: (model, cells to change)}."""
from finance_models import MODELS, across, book


def insurer():
    """A motor insurer's underwriting result, three years."""
    c = "CDE"
    return book(
        Drivers=[("Driver", "Value", "Unit", "Source"), ("Written premium growth", 0.08, "%", "Plan"), ("Ceded to reinsurers", 0.25, "%", "Treaty"), ("Loss ratio, own account", 0.66, "%", "Actuary, 2026 report"),
                 ("Acquisition cost, % of written premium", 0.17, "%", "Last year"), ("Administration costs", 14, "$m", "Budget"), ("Yield on investments", 0.045, "%", "Treasury"), ("Tax rate", 0.2, "%", "Law"),
                 ("Reinsurance commission", 0.22, "% of ceded premium", "Treaty")],
        Result=[("$m", "2026", "2027", "2028", "2029"), ["Gross written premium", 240] + [f"={p}2*(1+Drivers!$B$2)" for p in "BCD"], ["Net written premium"] + [f"={k}2*(1-Drivers!$B$3)" for k in "BCDE"],
                ["Unearned premium, net, at year end"] + [f"={k}3/2" for k in "BCDE"], across("Net earned premium", "={c}3+{p}4-{c}4", c, [None]), across("Net claims incurred", "={c}5*Drivers!$B$4", c, [None]),
                across("Acquisition costs less reinsurance commission", "={c}2*Drivers!$B$5-({c}2-{c}3)*Drivers!$B$9", c, [None]), across("Administration costs", "=Drivers!$B$6", c, [None]),
                across("Underwriting result", "={c}5-{c}6-{c}7-{c}8", c, [None]), ["Investments", 210] + [f"={p}10+{k}9+{k}11-{k}12" for p, k in zip("BCD", c)],
                across("Investment income", "={p}10*Drivers!$B$7", c, [None]), across("Tax", "=MAX(0,{c}9+{c}11)*Drivers!$B$8", c, [None]), across("Net profit", "={c}9+{c}11-{c}12", c, [None]),
                across("Loss ratio", "={c}6/{c}5", c, [None]), across("Combined ratio", "=({c}6+{c}7+{c}8)/{c}5", c, [None])])


def couverture():
    """La couverture de change d'un importateur, quatre trimestres."""
    c = "BCDE"
    return book(
        Donnees=[("Donnée", "Valeur", "Unité", "Source"), ("Cours comptant EUR/USD", 1.08, "USD pour 1 EUR", "Banque, 2 janvier"), ("Taux euro", 0.025, "% par an", "Banque"), ("Taux dollar", 0.045, "% par an", "Banque"),
                 ("Part couverte", 0.7, "%", "Politique de trésorerie"), ("Cours budget", 1.07, "USD pour 1 EUR", "Budget"), ("Choc du dollar", -0.1, "%", "Test de la direction")],
        Couverture=[("Milliers", "T1 2027", "T2 2027", "T3 2027", "T4 2027"), ("Achats en dollars (kUSD)", 5200, 4800, 6100, 5600), ("Trimestres jusqu'à l'échéance", 1, 2, 3, 4),
                    across("Cours à terme", "=Donnees!$B$2*(1+Donnees!$B$4*{c}3/4)/(1+Donnees!$B$3*{c}3/4)", c), across("Montant couvert (kUSD)", "={c}2*Donnees!$B$5", c),
                    across("Cours comptant après le choc", "=Donnees!$B$2*(1+Donnees!$B$7)", c), across("Coût de la part couverte (kEUR)", "={c}5/{c}4", c), across("Coût du reste après le choc (kEUR)", "=({c}2-{c}5)/{c}6", c),
                    across("Coût total après le choc (kEUR)", "={c}7+{c}8", c), across("Coût au cours budget (kEUR)", "={c}2/Donnees!$B$6", c), across("Écart avec le budget (kEUR)", "={c}9-{c}10", c)],
        Synthese=[("Mesure", "Valeur"), ("Écart total avec le budget (kEUR)", "=SUM(Couverture!B11:E11)"), ("Cours moyen obtenu", "=SUM(Couverture!B2:E2)/SUM(Couverture!B9:E9)"),
                  ("Écart en % du budget", "=B2/SUM(Couverture!B10:E10)")])


ALL = {**MODELS, "insurer": insurer, "couverture": couverture}


def row(sheet, cols, formula):
    """The same formula along a row: {c} the column, {p} the one before, {n} the one after, {r} for a list the row."""
    at, cells = formula[0], formula[1]
    return [(sheet, f"{c}{at}", cells.format(c=c, p=chr(ord(c) - 1), n=chr(ord(c) + 1))) for c in cols]


FAULTS = {
    # lending
    "cover on revenue": ("solar", row("Debt and cash", "CDEFGHIJ", (11, "={c}3/{c}10")), "Debt and cash!C11"),
    "ar loan to value on the opening loan of the first quarter": ("loan_ar", row("الجدول", "BCDEFGHI", (11, "=المدخلات!$B$2/المدخلات!$B$7")), "الجدول!B11"),
    "ar yearly cover on one quarter of debt service": ("loan_ar", row("السيناريوهات", "BC", (5, "=الجدول!B9*2")), "السيناريوهات!B5"),
    # valuation
    "terminal value discounted a year too far": ("dcf_june", [("Value", "B4", "=B3*'Cash flows'!J6/(1+Drivers!C10)"), ("Checks", "B3", "=ABS(NPV(Drivers!C10,'Cash flows'!I2:I6)+Value!B4-Value!B5)<0.01")], "Value!B4"),
    "free cash flow leaves out the tax": ("dcf_june", [("Cash flows", f"I{r}", f"=C{r}-G{r}-H{r}") for r in range(2, 7)], "Cash flows!I2"),
    "beta relevered without the tax": ("wacc", [("WACC", "B4", "=Peers!G6*(1+Peers!F6)")], "WACC!B4"),
    "cost of equity adds the whole market return": ("wacc", [("WACC", "B6", "=B2+B4*(B3+B2)")], "WACC!B6"),
    # deals
    "fr return over four years": ("lbo_fr", [("Rendement", "B7", "=B6^(1/4)-1")], "Rendement!B7"),
    "new shares for the whole price": ("merger", row("Accretion", "BC", (7, "=Deal!$B$6/Deal!$B$2")), "Accretion!B7"),
    "synergies after tax before tax": ("merger", [("Accretion", "C4", "=Deal!B10")], "Accretion!C4"),
    "ownership before the money": ("captable", [("Round", "B5", "=B3/B2")], "Round!B5"),
    "carry on what was paid out": ("fund", [("Returns", "B6", "=MAX(0,Flows!D8)*Terms!B5")], "Returns!B6"),
    # accounts
    "receivable days on cost": ("statements", row("Statements", "CDE", (15, "={c}3*Inputs!$B$8/365")), "Statements!C15"),
    "tax before interest": ("statements", row("Statements", "CDE", (11, "={c}8*Inputs!$B$7")), "Statements!C11"),
    "return on closing equity": ("bank", row("Bank", "CDE", (16, "={c}11/{c}13")), "Bank!C16"),
    "cost to income on gross interest": ("bank", row("Bank", "CDE", (17, "={c}8/{c}4")), "Bank!C17"),
    "balance sheet at the average rate": ("group", [("Group", "C5", "=Europe!C7*Rates!$C$4"), ("Group", "C6", "=Europe!C8*Rates!$C$4")], "Group!C5"),
    # planning
    "fr variance on the actual": ("budget_fr", [("Budget", f"E{r}", f"=D{r}/C{r}") for r in range(2, 11)], "Budget!E2"),
    "margin on contribution": ("pricing", row("Options", "BCDE", (10, "={c}7/{c}5")), "Options!B10"),
    # treasury
    "weekly interest on a monthly rate": ("cash13", row("Cash flow", "BCDEFGHIJKLMN", (7, "=-Assumptions!$B$10*Assumptions!$B$9/12")), "Cash flow!B7"),
    "lowest cash is the average": ("cash13", [("Summary", "B6", "=AVERAGE('Cash flow'!B11:N11)")], "Summary!B6"),
    "fr forward the wrong way round": ("couverture", row("Couverture", "BCDE", (4, "=Donnees!$B$2*(1+Donnees!$B$3*{c}3/4)/(1+Donnees!$B$4*{c}3/4)")), "Couverture!B4"),
    "fr dollars multiplied by the rate": ("couverture", row("Couverture", "BCDE", (10, "={c}2*Donnees!$B$6")), "Couverture!B10"),
    # property
    "yield on the gross rent": ("realestate", [("Returns", "B5", "=Cash!C2/Assumptions!D9")], "Returns!B5"),
    "exit value on rent before costs": ("realestate", [("Cash", "G7", "=(G2+G3)/Assumptions!D6")], "Cash!G7"),
    "ar multiple on revenue": ("hotel_ar", [("العائد", "F4", "=النموذج!E4*الافتراضات!B9")], "العائد!F4"),
    # insurance
    "claims on written premium": ("insurer", row("Result", "CDE", (6, "={c}3*Drivers!$B$4")), "Result!C6"),
    "combined ratio on gross premium": ("insurer", row("Result", "CDE", (15, "=({c}6+{c}7+{c}8)/{c}2")), "Result!C15"),
    # funds and projects
    "paid in counts what came back": ("fund", [("Returns", "B4", "=Flows!D8/Terms!B2")], "Returns!B4"),
    "royalty on profit": ("mine", row("Mine plan", "CDEFGH", (4, "=-({c}3+{c}5)*Inputs!$B$4")), "Mine plan!C4"),
}
RIGHT = {
    "interest on 360 days, said": ("cash13", [*row("Cash flow", "BCDEFGHIJKLMN", (7, "=-Assumptions!$B$10*Assumptions!$B$9*7/360")), ("Cash flow", "O7", "Actual days over 360, as the facility letter sets it")]),
    "middle of the year, said": ("dcf_june", [*[("Cash flows", f"J{k + 2}", f"=1/(1+Drivers!$C$10)^{k + 0.5}") for k in range(5)], ("Value", "B4", "=B3/(1+Drivers!C10)^5"), ("Value", "C4", "Terminal value is taken at the end of year five"),
                                              ("Checks", "B3", "=ABS(NPV(Drivers!C10,'Cash flows'!I2:I6)*(1+Drivers!C10)^0.5+Value!B4-Value!B5)<0.01"), ("Cash flows", "A8", "Cash flows are discounted from the middle of each year")]),
    "return on opening equity, said": ("bank", [("Bank", "A16", "Return on equity"), *row("Bank", "CDE", (16, "={c}11/{p}13")), ("Bank", "F16", "On opening equity, as the bank reports it to its board")]),
    "ar loan to value on the opening loan, said": ("loan_ar", [*row("الجدول", "BCDEFGHI", (11, "={c}5/المدخلات!$B$7")), ("الجدول", "J11", "على الرصيد الافتتاحي كما ينص عقد التمويل")]),
    "synergies before tax, said": ("merger", [("Accretion", "A4", "Synergies before tax"), ("Accretion", "C4", "=Deal!B10"), ("Accretion", "D4", "Shown before tax on purpose: the target's losses cover the tax until 2031")]),
    "fr cover before the tax, said": ("lbo_fr", [*row("Projections", "CDEFG", (16, "=({c}3-{c}10)/{c}6")), ("Projections", "H16", "EBITDA moins investissements, définition du contrat de prêt")]),
    "ar 360 nights, said": ("hotel_ar", [("النموذج", "B2", "=الافتراضات!B2*360*الافتراضات!B3*الافتراضات!B4/1000"), ("النموذج", "F2", "تحسب السنة 360 ليلة بسبب أيام الصيانة")]),
    "receivables on average days": ("insurer", []), "couverture": ("couverture", []), "solar": ("solar", []), "statements": ("statements", []), "realestate": ("realestate", []), "wacc": ("wacc", []),
}


def built(model: str, cells: list):
    wb = ALL[model]()
    for sheet, ref, value in cells:
        wb[sheet][ref] = value
    return wb
