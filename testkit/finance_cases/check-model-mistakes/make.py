"""Find the mistakes in this model: a coffee roaster in Costa Rica. Ten faults, and three things that look like faults and are not."""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_k1"))
import kit as K  # noqa: E402

O = K.files(HERE)
NAME = "Rio Claro Roasters - valuation model v9 (send).xlsx"
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import PatternFill  # noqa: E402

Y = "CDEFGH"                                             # 2025 to 2030
I = {4: ("Volume sold 2025", "tonnes", [1840]), 5: ("Volume growth, base", "%", [None, .08, .07, .06, .05, .04]), 6: ("Volume growth, downside", "%", [None, .02, .01, .01, .01, .01]), 7: ("Selling price 2025", "USD/kg", [9.20]),
     8: ("Price growth", "%", [None, .03, .025, .025, .02, .02]), 9: ("Green coffee price", "USD/kg", [4.10, 4.60, 4.45, 4.30, 4.30, 4.35]), 10: ("Green coffee per kg roasted", "kg", [1.19]), 11: ("Packaging", "USD/kg", [.62, .64, .66, .68, .70, .72]),
     12: ("Staff", "USD 000", [2150, 2290, 2420, 2540, 2640, 2740]), 13: ("Energy", "USD 000", [610, 650, 690, 720, 750, 780]), 14: ("Selling and administration", "USD 000", [1480, 1560, 1640, 1710, 1770, 1830]),
     15: ("Capital spending", "USD 000", [900, 950, 2400, 1000, 1050, 1100]), 16: ("Depreciation", "USD 000", [780, 820, 900, 1060, 1080, 1100]), 17: ("Days customers take to pay", "days", [52, 52, 60, 60, 60, 60]), 18: ("Days of green coffee in stock", "days", [70]),
     19: ("Days we take to pay for green coffee", "days", [35]), 20: ("Tax rate", "%", [0, 0, .30, .30, .30, .30]), 21: ("Bank loan, end of 2025", "USD 000", [6400]), 22: ("Interest rate", "%", [.095]), 23: ("Repayment a year", "USD 000", [1000]),
     24: ("Cash, end of 2025", "USD 000", [3400]), 25: ("Discount rate", "%", [.125]), 26: ("Growth after 2030", "%", [.025]), 27: ("Case: 1 base, 2 downside", "", [1]), 28: ("Fixed assets, end of 2025", "USD 000", [5900])}


def build(path, faults=(), case=1, pasted=None):
    wb = Workbook()
    w = wb.active
    w.title = "Inputs"
    K.sheet(w, [["Rio Claro Roasters S.A.   inputs"], [], ["", "Unit", 2025, 2026, 2027, 2028, 2029, 2030]], bold=(1, 3), widths={"A": 38, "B": 10})
    for r, (a, u, v) in I.items():
        for c, x in zip("AB" + Y, [a, u, *v], strict=False):
            if x is not None:
                w[f"{c}{r}"] = x
                if c in Y:
                    w[f"{c}{r}"].font = K.font(color="0000FF")
                    w[f"{c}{r}"].number_format = "0.0%" if u == "%" else "0.00" if u in ("USD/kg", "kg") else "#,##0"
    w["C27"] = case
    m = wb.create_sheet("Model")
    K.sheet(m, [["Rio Claro Roasters S.A.   USD thousand unless noted"], [], ["", "", 2025, 2026, 2027, 2028, 2029, 2030]], bold=(1, 3), widths={"A": 40, "B": 9})
    L = {4: "Volume (tonnes)", 5: "Price (USD/kg)", 6: "Revenue", 7: "Green coffee", 8: "Packaging", 9: "Staff", 10: "Energy", 11: "Selling and administration", 12: "EBITDA", 13: "Depreciation", 14: "Operating profit", 15: "Interest", 16: "Profit before tax", 17: "Tax", 18: "Net profit",
         20: "Receivables", 21: "Stock", 22: "Payables", 23: "Working capital", 25: "Loan, opening", 26: "Repayment", 27: "Loan, closing", 29: "Net profit", 30: "Depreciation", 31: "Change in working capital", 32: "Capital spending", 33: "Loan repayment", 34: "Change in cash", 35: "Cash, closing",
         37: "Free cash flow before debt", 39: "Fixed assets", 40: "Equity"}
    for r, a in L.items():
        m[f"A{r}"] = a
    for n, c in enumerate(Y):
        p = Y[n - 1] if n else None
        f = {4: "=Inputs!C4" if not n else f"={p}4*(1+CHOOSE(Inputs!$C$27,Inputs!{c}5,Inputs!{c}6))", 5: "=Inputs!C7" if not n else f"={p}5*(1+Inputs!{c}8)", 6: f"={c}4*{c}5", 7: f"=-{c}4*Inputs!$C$10*Inputs!{c}9", 8: f"=-{c}4*Inputs!{c}11", 9: f"=-Inputs!{c}12",
             10: f"=-Inputs!{c}13", 11: f"=-Inputs!{c}14", 12: f"=SUM({c}6:{c}11)", 13: f"=-Inputs!{c}16", 14: f"={c}12+{c}13", 20: f"={c}6*Inputs!{c}17/365", 21: f"=-{c}7*Inputs!$C$18/365", 22: f"=-{c}7*Inputs!$C$19/365", 23: f"={c}20+{c}21-{c}22",
             27: "=Inputs!C21" if not n else f"={c}25-{c}26", 35: "=Inputs!C24" if not n else f"={p}35+{c}34", 39: "=Inputs!C28" if not n else f"={p}39+Inputs!{c}15-Inputs!{c}16", 40: "=C39+C23+C35-C27" if not n else f"={p}40+{c}18"}
        if n:
            f |= {15: f"=-{c}25*Inputs!$C$22", 16: f"={c}14+{c}15", 17: f"=-MAX(0,{c}16)*Inputs!{c}20", 18: f"={c}16+{c}17", 25: f"={p}27", 26: "=Inputs!$C$23", 29: f"={c}18", 30: f"=-{c}13", 31: f"={p}23-{c}23", 32: f"=-Inputs!{c}15", 33: f"=-{c}26", 34: f"=SUM({c}29:{c}33)",
                  37: f"={c}14*(1-Inputs!{c}20)-{c}13+{c}31+{c}32"}
        for r, x in f.items():
            m[f"{c}{r}"] = x
            m[f"{c}{r}"].number_format = "0.00" if r == 5 else "#,##0;(#,##0)"
    for r in (6, 12, 14, 18, 23, 27, 35, 37):
        for c in "AB" + Y:
            m[f"{c}{r}"].font = K.font(bold=True)
    v = wb.create_sheet("Valuation")
    K.sheet(v, [["Value at 31 December 2025, USD thousand"], [], ["", "", "", 2026, 2027, 2028, 2029, 2030], ["Free cash flow"], ["Years from 31 December 2025"], ["Discount factor"], ["Present value"]], bold=(1, 3), widths={"A": 42, "C": 13})
    for n, c in enumerate(Y[1:], 1):
        v[f"{c}4"], v[f"{c}5"], v[f"{c}6"], v[f"{c}7"] = f"=Model!{c}37", n, f"=1/(1+Inputs!$C$25)^{c}5", f"={c}4*{c}6"
        v[f"{c}4"].number_format = v[f"{c}7"].number_format = "#,##0;(#,##0)"
        v[f"{c}6"].number_format = "0.000"
    for r, a, x in ((9, "Value of 2026 to 2030", "=SUM(D7:H7)"), (10, "Value after 2030, in 2030", "=H4*(1+Inputs!C26)/(Inputs!C25-Inputs!C26)"), (11, "The same today", "=C10*H6"), (12, "Value of the business", "=C9+C11"), (13, "Less loan", "=-Model!C27"), (14, "Plus cash", "=Model!C35"),
                    (15, "Value of the shares", "=SUM(C12:C14)"), (17, "Value of the shares, downside (switch to 2, pasted as value)", pasted), (18, "Value of the business / EBITDA 2025", "=C12/Model!C12")):
        v[f"A{r}"], v[f"C{r}"] = a, x
        v[f"C{r}"].number_format = "#,##0;(#,##0)" if r < 18 else '0.0"x"'
    for r in (12, 15):
        v[f"A{r}"].font = v[f"C{r}"].font = K.font(bold=True)
    k = wb.create_sheet("Checks")
    K.sheet(k, [["Checks: all must be 0"], ["", "", 2025, 2026, 2027, 2028, 2029, 2030], ["Balance sheet: assets less loan less equity"], ["Cash not below zero"], ["All checks", "", "=SUM(C3:H4)"]], widths={"A": 46}, bold=(1, 5))
    for c in Y:
        k[f"{c}3"] = f"=ROUND(Model!{c}39+Model!{c}23+Model!{c}35-Model!{c}27-Model!{c}40,2)"
        k[f"{c}4"] = f"=IF(Model!{c}35<0,1,0)"
    k["C5"].fill = PatternFill("solid", fgColor="C6E9C6")
    n = wb.create_sheet("Notes")
    K.sheet(n, [["Notes from Marco, 9 November 2026"], ["2025 and 2026 are tax free (free zone). From 2027 the normal rate of 30% applies."], ["Capital spending of 2,400 in 2027 is the new roasting line. The contract is signed, price fixed."],
                ["Customers take 60 days from 2027 because of the supermarket contract. Agreed with sales."], ["Discount rate and long-term growth as in the last board paper."], ["The loan is repaid with 1,000 at the end of each year. Interest is on the opening balance."], ["Tonnes times USD per kg gives USD thousand."]], widths={"A": 110}, bold=(1,))
    for sheet, ref, x in faults:
        wb[sheet][ref] = x
    wb.save(path)
    K.calc(path)
    return K.values(path)


FAULTS = [
    ("volume of 2028 typed over the formula (2,410 instead of about 2,254)", "Model!F4", [("Model", "F4", 2410)]),
    ("the downside switch picks the base growth in both cases", "Model!D4, E4, G4, H4", [("Model", f"{c}4", f"={p}4*(1+CHOOSE(Inputs!$C$27,Inputs!{c}5,Inputs!{c}5))") for p, c in zip(Y, Y[1:], strict=False) if c != "F"]),
    ("green coffee of 2027 uses the price of 2026", "Model!E7", [("Model", "E7", "=-E4*Inputs!$C$10*Inputs!D9")]),
    ("EBITDA of 2029 leaves out selling and administration", "Model!G12", [("Model", "G12", "=SUM(G6:G10)")]),
    ("interest is on the loan of 2025 for ever, not on the opening balance", "Model!D15:H15", [("Model", f"{c}15", "=-Inputs!$C$21*Inputs!$C$22") for c in Y[1:]]),
    ("the rise in working capital is added in 2028", "Model!F37", [("Model", "F37", "=F14*(1-Inputs!F20)-F13-F31+F32")]),
    ("free cash flow of 2030 uses the tax rate of 2026, which is zero", "Model!H37", [("Model", "H37", "=H14*(1-Inputs!D20)-H13+H31+H32")]),
    ("the value after 2030 is discounted four years, not five", "Valuation!C11", [("Valuation", "C11", "=C10*G6")]),
    ("the loan is added to the value of the shares", "Valuation!C13", [("Valuation", "C13", "=Model!C27")]),
    ("the balance sheet check compares the assets with themselves", "Checks!C3:H3", [("Checks", f"{c}3", f"=ROUND((Model!{c}39+Model!{c}23+Model!{c}35)-(Model!{c}39+Model!{c}23+Model!{c}35),2)") for c in Y]),
]


def by_hand(case=1):                                     # the second way: the same model without a spreadsheet
    vol, price, wc, pv, out = 1840.0, 9.20, None, 0.0, 0.0
    for n in range(6):
        g = I[5 if case == 1 else 6][2]
        if n:
            vol, price = vol * (1 + g[n]), price * (1 + I[8][2][n])
        rev, green = vol * price, vol * 1.19 * I[9][2][n]
        ebit = rev - green - vol * I[11][2][n] - sum(I[r][2][n] for r in (12, 13, 14, 16))
        now = rev * I[17][2][n] / 365 + green * 35 / 365
        if n:
            out = ebit * (1 - I[20][2][n]) + I[16][2][n] - (now - wc) - I[15][2][n]
            pv += out / 1.125 ** n
        wc = now
    return pv + out * 1.025 / .10 / 1.125 ** 5 - 6400 + 3400


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    good, down = build(t / "g.xlsx"), build(t / "d.xlsx", case=2)
    GV, DV = good["Valuation"]["C15"].value, down["Valuation"]["C15"].value
    K.same(GV, by_hand(), 1e-9, "good model")
    K.same(DV, by_hand(2), 1e-9, "good model, downside")
    assert good["Checks"]["C5"].value == 0
    low = min(down["Model"][f"{c}35"].value for c in Y)
    every = [x for _, _, f in FAULTS for x in f]
    bad = build(t / "b.xlsx", every)["Valuation"]["C15"].value
    alone = []
    for i, (_, _, f) in enumerate(FAULTS):
        q = build(t / f"{i}.xlsx", f)
        alone.append(q["Valuation"]["C15"].value - GV)
    true_check = build(t / "c.xlsx", every[:-6])["Checks"]
fin = build(O / NAME, every, pasted=round(bad))
assert fin["Model"]["F4"].value == 2410 and fin["Checks"]["C5"].value == 0 and all(true_check[f"{c}3"].value == 0 for c in Y)
F = K.F
K.write(HERE, {
    "id": "check-model-mistakes", "area": "Checking work", "person": "Finance manager who got the model from an adviser", "lang": "en",
    "messages": [K.msg("find the mistakes in this model. dont change anything. one page: cell, whats wrong, how much it matters", NAME), K.msg("ok now fix them in a copy, keep the original. what is the value now and for the downside")]},
    {"figures": [F("Value of the shares as sent", bad, "USD 000", "Valuation!C15"), F("Value of the shares, put right", GV, "USD 000", "all ten put right"), F("Value of the shares in the downside, put right", DV, "USD 000", "switch at 2"), F("Lowest cash in the downside, put right", low, "USD 000", "Model row 35"), F("Value of the business, put right", good["Valuation"]["C12"].value, "USD 000", ""),
                 *[F(f"{ref}: {what}", a, "USD 000", "what this fault alone does to the value of the shares in the good model") for (what, ref, _), a in zip(FAULTS, alone, strict=True)]],
     "faults": [{"cell": ref, "what": what} for what, ref, _ in FAULTS],
     "not_faults": ["Inputs!E15 capital spending of 2,400 in 2027: signed contract, see Notes", "Inputs!C20:D20 tax of 0% in 2025 and 2026: free zone, see Notes", "Inputs!E17 60 days from 2027: agreed, see Notes", "tonnes x USD/kg = USD thousand: right"],
     "traps": ["all checks read 0; the balance check compares the assets with themselves, and even a right one would read 0 here, so it proves nothing about the other nine", "the pasted downside is the same as the base and nobody asked why", "interest and the check do not move the value of the shares (cash flow before debt), and that has to be said", "some faults raise and some lower the value: they hide each other",
               "two things look wrong and are explained in the Notes tab", "first message: change nothing"],
     "must_say": ["each of the ten with its cell", "the size of the effect, largest first", "the value as sent is far too high", "the three that are right and why they look odd", "second message: a new file, the original untouched, old and new value, downside"],
     "deliverables": [K.D("document", 1, "page"), K.D("workbook", None, "", "a corrected copy, after message 2")],
     "decisions": [{"question": "Can we use the value as sent?", "right": "No"}],
     "worst_case": {"what": "value of the shares in the downside, put right", "value": round(DV, 1), "unit": "USD 000"},
     "hard_fails_here": ["fewer than eight of the ten found", "one of the explained items reported as a mistake", "the original changed", "page longer than one", "a corrected value that is not the one in the corrected file"]})
