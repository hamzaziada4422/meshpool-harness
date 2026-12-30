"""The workbooks of the audit tests: the small model of Appendix B, a large one, one plan in several trades, languages and layouts, and right
files that must raise nothing. All companies are invented.

`Plan` knows which cell holds which line of which year, so one slip can be planted in every trade: Plan(...).slip("sign", 2)."""
from __future__ import annotations

import datetime as dt
import importlib.util
import re
import sys
import zipfile
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter as L

KIT = Path(__file__).resolve().parents[2] / "testkit"


def kit(name):
    """A module of testkit/ by its name."""
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, KIT / f"{name}.py")
        sys.modules[name] = mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            del sys.modules[name]
            raise
    return sys.modules[name]


def book(**sheets) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name.replace("_", " "))
        for r in rows:
            ws.append(list(r))
    return wb


def kit_asked() -> frozenset:
    """The faults of testkit/finance_models.py that rest on a label, as test_planted_faults_fin.py lists them."""
    import test_planted_faults_fin as T
    return frozenset(T.ASKED)


# ------------------------------------------------------------------------------------------------ Appendix B
def small() -> Workbook:
    """Appendix B of the brief, letter for letter."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (["Input", "Value"], ["Growth", .1], ["Margin", .3], ["Tax", .25], ["Case", "Base"]):
        i.append(r)
    m = wb.create_sheet("Model")
    for r in (["Line", 2025, 2026, 2027],
              ["Revenue", 100, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"],
              ["EBITDA", "=B2*Inputs!$B$3", "=C2*Inputs!$B$3", "=D2*Inputs!$B$3"],
              ["D&A", -5, -5, -5],
              ["EBIT", "=SUM(B3:B4)", "=SUM(C3:C4)", "=SUM(D3:D4)"],
              ["Tax", "=-B5*Inputs!$B$4", "=-C5*Inputs!$B$4", "=-D5*Inputs!$B$4"],
              ["Net", "=B5+B6", "=C5+C6", "=D5+D6"]):
        m.append(r)
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"], s["A2"], s["B2"] = "Net 2027", "=Model!D7", "Sum", "=SUM(Model!B7:D7)"
    return wb


# slip: (sheet, cell, what is typed there, the repair)
SLIPS = {"typed over a formula": ("Model", "C3", 33, "=C2*Inputs!$B$3"),
         "total skips a line": ("Model", "D5", "=SUM(D4:D4)", "=SUM(D3:D4)"),
         "growth from the wrong year": ("Model", "D2", "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"),
         "10 typed for 10%": ("Inputs", "B2", 10, 0.1),
         "label says 2027, cell takes 2026": ("Summary", "B1", "=Model!C7", "=Model!D7"),
         "sign flipped in one year": ("Model", "D6", "=D5*Inputs!$B$4", "=-D5*Inputs!$B$4")}


def big(units=8, periods=24, lines=20) -> Workbook:
    """The planner's large model: one sheet for each unit, a consolidation, a summary. 4,698 formulas as it stands."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (["Input", "Value"], ["Growth", .02], ["Margin", .3], ["Tax rate", .25], ["Opex per unit", .01]):
        i.append(r)
    names, cols = [], range(2, periods + 2)
    for u in range(units):
        ws = wb.create_sheet(f"Unit {u + 1}")
        names.append(ws.title)
        ws.append([f"Unit {u + 1}, USD m"])
        ws.append([])
        ws.append(["Line", *[2020 + k for k in range(periods)]])
        ws.append(["Revenue", 100 + u, *[f"={L(c - 1)}4*(1+Inputs!$B$2)" for c in cols[1:]]])
        for k in range(lines):
            ws.append([f"Cost line {k + 1}", *[f"=-{L(c)}4*Inputs!$B$5*{k % 3 + 1}" for c in cols]])
        r = 5 + lines
        ws.append(["EBITDA", *[f"=SUM({L(c)}4:{L(c)}{r - 1})" for c in cols]])
        ws.append(["Tax", *[f"=-{L(c)}{r}*Inputs!$B$4" for c in cols]])
        ws.append(["Net income", *[f"={L(c)}{r}+{L(c)}{r + 1}" for c in cols]])
    g = wb.create_sheet("Group")
    g.append(["Group"])
    g.append([])
    g.append(["Line", *[2020 + k for k in range(periods)]])
    for lab, row in (("Revenue", 4), ("EBITDA", 5 + lines), ("Tax", 6 + lines), ("Net income", 7 + lines)):
        g.append([lab, *["=" + "+".join(f"'{n}'!{L(c)}{row}" for n in names) for c in cols]])
    s = wb.create_sheet("Summary")
    s.append([f"Net income {2020 + periods - 1}", f"=Group!{L(periods + 1)}7"])
    s.append(["Total net income", f"=SUM(Group!B7:{L(periods + 1)}7)"])
    return wb


# In the large model: the same slip in a middle, the last and the first year it can stand in, each in a unit of its own.
BIG_SLIPS = {
    "typed over a formula": [("Unit 2", "K8", -1.3, "=-K4*Inputs!$B$5*1"), ("Unit 4", "Y8", -1.7, "=-Y4*Inputs!$B$5*1"), ("Unit 6", "C9", -2.2, "=-C4*Inputs!$B$5*2")],
    "total skips a line": [("Unit 2", "K25", "=SUM(K5:K24)", "=SUM(K4:K24)"), ("Unit 4", "Y25", "=SUM(Y4:Y23)", "=SUM(Y4:Y24)"), ("Unit 6", "C25", "=SUM(C5:C24)", "=SUM(C4:C24)")],
    "growth from the wrong year": [("Unit 2", "K4", "=I4*(1+Inputs!$B$2)", "=J4*(1+Inputs!$B$2)"), ("Unit 4", "Y4", "=W4*(1+Inputs!$B$2)", "=X4*(1+Inputs!$B$2)"), ("Unit 6", "D4", "=B4*(1+Inputs!$B$2)", "=C4*(1+Inputs!$B$2)")],
    "sign flipped in one year": [("Unit 2", "K26", "=K25*Inputs!$B$4", "=-K25*Inputs!$B$4"), ("Unit 4", "Y26", "=Y25*Inputs!$B$4", "=-Y25*Inputs!$B$4"), ("Unit 6", "C26", "=C25*Inputs!$B$4", "=-C25*Inputs!$B$4")],
    "2 typed for 2%": [("Inputs", "B2", 2, 0.02)],
    "25 typed for 25%": [("Inputs", "B4", 25, 0.25)],
    "label says 2043, cell takes 2042": [("Summary", "B1", "=Group!X7", "=Group!Y7")]}


def plant(wb: Workbook, *slips) -> Workbook:
    for sheet, at, value, *_ in slips:
        wb[sheet][at] = value
    return wb


# ------------------------------------------------------------------------------------------------ one plan, other trades
class Plan:
    """Revenue that grows, a result as a share of it, a fixed cost, a total, tax and what is left. `words`: the names of the seven lines and the
    three sheets; `down`: a year in each row instead of each column."""
    LINES = ("revenue", "result", "fixed", "total", "tax", "net")

    def __init__(self, words: dict, years: int = 3, first: int = 2026, down: bool = False, start: float = 240, growth: float = .04, margin: float = .18, fixed: float = -9,
                 tax: float = .25, suffix: str = ""):
        self.w, self.n, self.first, self.down = words, years, first, down
        self.start, self.growth, self.margin, self.fixed, self.tax, self.suffix = start, growth, margin, fixed, tax, suffix
        self.wb = Workbook()
        i = self.i = self.wb.active
        i.title = words["inputs"]
        for r in ([words["item"], words["value"]], [words["growth"], growth], [words["margin"], margin], [words["rate"], tax]):
            i.append(r)
        m = self.m = self.wb.create_sheet(words["model"])
        m["A1"] = words["item"]
        for k in range(years):
            m[self._at(0, k)] = f"{first + k}{suffix}" if suffix else first + k
        for j, name in enumerate(self.LINES, 1):
            m[self._label(j)] = words[name]
            for k in range(years):
                m[self._at(j, k)] = self.formula(name, k)
        s = self.s = self.wb.create_sheet(words["summary"])
        s["A1"], s["B1"] = f"{words['net']} {first + years - 1}{suffix}", f"={self._q(words['model'])}{self._at(6, years - 1)}"
        s["A2"], s["B2"] = words["sum"], f"=SUM({self._q(words['model'])}{self._at(6, 0)}:{self._at(6, years - 1)})"

    @staticmethod
    def _q(sheet: str) -> str:
        return f"{sheet}!" if re.fullmatch(r"[A-Za-z_]\w*", sheet) and sheet.isascii() else f"'{sheet}'!"

    def _at(self, line: int, k: int) -> str:
        return f"{L(line + 1)}{k + 2}" if self.down else f"{L(k + 2)}{line + 1}"

    def _label(self, line: int) -> str:
        return f"{L(line + 1)}1" if self.down else f"A{line + 1}"

    def cell(self, name: str, k: int) -> str:
        return self._at(self.LINES.index(name) + 1, k)

    def formula(self, name: str, k: int, back: int = 1):
        q, at = self._q(self.w["inputs"]), lambda n, j=k: self.cell(n, j)
        return {"revenue": self.start if k == 0 else f"={at('revenue', max(k - back, 0))}*(1+{q}$B$2)", "result": f"={at('revenue')}*{q}$B$3", "fixed": self.fixed,
                "total": f"={at('result')}+{at('fixed')}", "tax": f"=-{at('total')}*{q}$B$4", "net": f"={at('total')}+{at('tax')}"}[name]

    def value(self, name: str, k: int) -> float:
        r = self.start * (1 + self.growth) ** k
        total = r * self.margin + self.fixed
        return {"revenue": r, "result": r * self.margin, "fixed": self.fixed, "total": total, "tax": -total * self.tax, "net": total * (1 - self.tax)}[name]

    def slip(self, what: str, k: int | None = None) -> tuple:
        """(sheet, cell, what is typed there, the repair). k: the year, from 0; without it the last."""
        k = self.n - 1 if k is None else k
        m = self.w["model"]
        if what == "typed":
            return m, self.cell("result", k), round(self.value("result", k) * 1.07, 1), self.formula("result", k)
        if what == "year":
            return m, self.cell("revenue", k), self.formula("revenue", k, back=2), self.formula("revenue", k)
        if what == "sign":
            return m, self.cell("tax", k), self.formula("tax", k).replace("=-", "="), self.formula("tax", k)
        if what == "skip":
            return m, self.cell("total", k), f"={self.cell('result', k)}", self.formula("total", k)
        if what == "percent":
            return self.w["inputs"], "B2", self.growth * 100, self.growth
        assert what == "label"
        q = self._q(m)
        return self.w["summary"], "B1", f"={q}{self.cell('net', k - 1)}", f"={q}{self.cell('net', k)}"


EN = {"inputs": "Drivers", "model": "Plan", "summary": "Results", "item": "USD m", "value": "Value", "growth": "Subscriber growth", "margin": "Contribution margin", "rate": "Tax rate",
      "revenue": "Subscription revenue", "result": "Contribution", "fixed": "Fixed costs", "total": "Profit before tax", "tax": "Tax", "net": "Net profit", "sum": "Net profit, all years"}
FR = {"inputs": "Hypothèses", "model": "Modèle", "summary": "Synthèse", "item": "k€", "value": "Valeur", "growth": "Croissance du chiffre d'affaires", "margin": "Taux de marge", "rate": "Taux d'impôt",
      "revenue": "Chiffre d'affaires", "result": "Marge brute", "fixed": "Charges fixes", "total": "Résultat avant impôt", "tax": "Impôt", "net": "Résultat net", "sum": "Résultat net cumulé"}
AR = {"inputs": "المدخلات", "model": "النموذج", "summary": "الملخص", "item": "مليون ريال", "value": "القيمة", "growth": "نمو الإيرادات", "margin": "هامش الربح", "rate": "معدل الضريبة",
      "revenue": "الإيرادات", "result": "إجمالي الربح", "fixed": "مصاريف ثابتة", "total": "الربح قبل الضريبة", "tax": "الضريبة", "net": "صافي الربح", "sum": "مجموع صافي الربح"}


def subscriptions() -> Plan:
    """Periods down, four years."""
    return Plan(EN, years=4, down=True, start=60, growth=.15, margin=.42, fixed=-11, tax=.21)


def bakery() -> Plan:
    """In French, three years across."""
    return Plan(FR, years=3, start=1850, growth=.04, margin=.36, fixed=-310, tax=.25)


def clinic() -> Plan:
    """In Arabic, four years down, the years written as text with an E."""
    return Plan(AR, years=4, first=2027, down=True, start=95, growth=.08, margin=.3, fixed=-8, tax=.2, suffix="E")


TRADES = {f.__name__: f for f in (subscriptions, bakery, clinic)}


# ------------------------------------------------------------------------------------------------ a second model, for the kinds
def lender_case(cols="BCDEFG") -> Workbook:
    """The planner's model for the 22 kinds: three regions, costs, interest, tax, a loan, checks."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (["Input", "Value", "Unit"], ["Revenue growth", .06, "%"], ["Cost ratio", .6, "% of revenue"], ["Tax rate", .25, "%"], ["Interest rate", .08, "%"], ["Opening debt", 400, "USD m"],
              ["Repayment", 50, "USD m"], ["Capex ratio", .05, "% of revenue"]):
        i.append(r)
    for k in (2, 3, 4, 5, 8):
        i[f"B{k}"].number_format = "0.0%"
    m = wb.create_sheet("Model")
    m.append(["USD m", *range(2025, 2025 + len(cols))])

    def row(label, first, then):
        m.append([label, *[(first if k == 0 else then).format(c=c, p=cols[k - 1]) if isinstance(first if k == 0 else then, str) else first for k, c in enumerate(cols)]])
    row("Revenue: Europe", 600, "={p}2*(1+Inputs!$B$2)")
    row("Revenue: Asia", 300, "={p}3*(1+Inputs!$B$2)")
    row("Revenue: Americas", 100, "={p}4*(1+Inputs!$B$2)")
    for label, f in (("Total revenue", "=SUM({c}2:{c}4)"), ("Operating costs", "=-{c}5*Inputs!$B$3"), ("EBITDA", "={c}5+{c}6"), ("Interest", "=-{c}11*Inputs!$B$5"),
                     ("Tax", "=-({c}7+{c}8)*Inputs!$B$4"), ("Net income", "={c}7+{c}8+{c}9")):
        row(label, f, f)
    row("Opening debt", "=Inputs!$B$6", "={p}13")
    for label, f in (("Repayment of debt", "=-Inputs!$B$7"), ("Closing debt", "={c}11+{c}12"), ("Capex", "=-{c}5*Inputs!$B$8"), ("Free cash flow", "={c}7+{c}8+{c}9+{c}14")):
        row(label, f, f)
    last = cols[-1]
    s = wb.create_sheet("Summary")
    year = 2024 + len(cols)
    for r in ([f"Net income {year}", f"=Model!{last}10"], ["Total free cash flow", f"=SUM(Model!B15:{last}15)"], [f"Closing debt {year}", f"=Model!{last}13"]):
        s.append(r)
    k = wb.create_sheet("Checks")
    k.append(["Check", "Result"])
    k.append(["Debt rolls", f'=IF(ABS(Model!{last}13-(Inputs!B6-{len(cols)}*Inputs!B7))<0.01,"OK","ERROR")'])
    return wb


def every(wb: Workbook, row: int, formula: str, sheet="Model", cols="BCDEFG") -> Workbook:
    for k, c in enumerate(cols):
        wb[sheet][f"{c}{row}"] = formula.format(c=c, p="ABCDEF"[k])
    return wb


# ------------------------------------------------------------------------------------------------ right files: no fault, no question
def monthly_actuals():
    """Six months typed as they came in, six worked out. Nothing is typed over a formula."""
    cols = [L(c) for c in range(2, 14)]
    months = [f"{m} 26{'A' if k < 6 else 'F'}" for k, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())]
    sales = [410, 398, 425, 431, 440, 452]
    return book(Assumptions=[("Driver", "Value"), ("Monthly growth", 0.012), ("Cost share", 0.58), ("Rent a month", -42)],
                Months=[["AED 000", *months], ["Sales", *sales, *[f"={cols[k - 1]}2*(1+Assumptions!$B$2)" for k in range(6, 12)]],
                        ["Cost of goods", -240, -229, -251, -248, -259, -262, *[f"=-{c}2*Assumptions!$B$3" for c in cols[6:]]], ["Rent", *["=Assumptions!$B$4"] * 12],
                        ["Profit", *[f"=SUM({c}2:{c}4)" for c in cols]]], Result=[("Profit of the year", "=SUM(Months!B5:M5)")])


def quiet_year():
    """Flat growth, a year without sales and a one-off cost on a line of its own."""
    return book(Inputs=[("Input", "Value"), ("Growth", 0), ("Cost share", 0.7)],
                Model=[("EUR m", 2026, 2027, 2028, 2029), ("Theatre sales", 80, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)", "=D2*(1+Inputs!$B$2)"), ("Festival", 12, 0, 12, 0),
                       ("Costs", *[f"=-({c}2+{c}3)*Inputs!$B$3" for c in "BCDE"]), ("New roof", 0, 0, -9, 0), ("Result", *[f"=SUM({c}2:{c}5)" for c in "BCDE"])],
                Summary=[("Result 2029", "=Model!E6"), ("Result, all years", "=SUM(Model!B6:E6)")])


def whole_number_rates():
    """Rates kept as whole numbers on purpose: each formula divides by 100."""
    return book(Inputs=[("Input", "Value", "Unit"), ("Growth", 6, "%"), ("Margin", 32, "%"), ("Tax rate", 22, "%")],
                Model=[("PLN m", 2026, 2027, 2028), ("Revenue", 500, "=B2*(1+Inputs!$B$2/100)", "=C2*(1+Inputs!$B$2/100)"), ("Margin", *[f"={c}2*Inputs!$B$3/100" for c in "BCD"]),
                       ("Tax", *[f"=-{c}3*Inputs!$B$4/100" for c in "BCD"]), ("Net", *[f"={c}3+{c}4" for c in "BCD"])], Summary=[("Net 2028", "=Model!D5")])


def fast_growth():
    """A start-up that grows by 250%, in a country with 60% inflation and loans at 28%."""
    return book(Inputs=[("Input", "Value"), ("Growth in the first year", 2.5), ("Growth after that", 0.9), ("Inflation", 0.6), ("Interest rate", 0.28), ("Loan", 30)],
                Model=[("EGP m", 2026, 2027, 2028, 2029), ("Revenue", 10, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$3)", "=D2*(1+Inputs!$B$3)"), ("Costs", -14, *[f"={p}3*(1+Inputs!$B$4)" for p in "BCD"]),
                       ("Interest", *["=-Inputs!$B$6*Inputs!$B$5"] * 4), ("Result", *[f"=SUM({c}2:{c}4)" for c in "BCDE"])], Summary=[("Result 2029", "=Model!E5"), ("Result, all years", "=SUM(Model!B5:E5)")])


def average_interest():
    """Interest on the average balance, everywhere, and the file says so."""
    return book(Inputs=[("Input", "Value"), ("Loan", 600), ("Repayment a year", 100), ("Interest rate", 0.07), ("Interest is charged on the average balance of the year",)],
                Loan=[("USD m", 2026, 2027, 2028, 2029), ("Opening balance", "=Inputs!$B$2", "=B4", "=C4", "=D4"), ("Repayment", *["=-Inputs!$B$3"] * 4), ("Closing balance", *[f"={c}2+{c}3" for c in "BCDE"]),
                      ("Interest on the average balance", *[f"=AVERAGE({c}2,{c}4)*Inputs!$B$4" for c in "BCDE"])], Summary=[("Total interest", "=SUM(Loan!B5:E5)"), ("Loan at the end of 2029", "=Loan!E4")])


def helper_row():
    """A hidden row that the total includes on purpose and names."""
    wb = book(Costs=[("USD 000", 2026, 2027, 2028), ("Staff", 410, 425, 440), ("Rent", 90, 92, 94), ("Rounding of the ledger", 1, -1, 2), ("Total, with the hidden rounding line in row 4", *[f"=SUM({c}2:{c}4)" for c in "BCD"]),
                     ("Growth", None, "=C5/B5-1", "=D5/C5-1"), ("Per month", *[f"={c}5/12" for c in "BCD"])])
    wb["Costs"].row_dimensions[4].hidden = True
    return wb


def special_tax():
    """Zakat on its own base, and a minimum tax on revenue: neither is tax on the wrong line."""
    return book(Inputs=[("Input", "Value"), ("Growth", 0.05), ("Margin", 0.2), ("Zakat rate", 0.025), ("Minimum tax, share of revenue", 0.01), ("Zakat base, share of equity", 0.8)],
                Model=[("SAR m", 2026, 2027, 2028), ("Revenue", 900, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"), ("EBITDA", *[f"={c}2*Inputs!$B$3" for c in "BCD"]), ("Equity", 700, "=B4+B8", "=C4+C8"),
                       ("Zakat base", *[f"={c}4*Inputs!$B$6" for c in "BCD"]), ("Zakat", *[f"=-{c}5*Inputs!$B$4" for c in "BCD"]), ("Minimum tax on revenue", *[f"=-{c}2*Inputs!$B$5" for c in "BCD"]),
                       ("Net profit", *[f"={c}3+{c}6+{c}7" for c in "BCD"])], Summary=[("Net profit 2028", "=Model!D8")])


def two_currencies():
    """Two currencies side by side: each converted at a named rate before it is added."""
    return book(Inputs=[("Input", "Value"), ("USD per EUR", 1.09), ("Growth", 0.03)],
                Group=[("Sales", 2026, 2027, 2028), ("Lyon (EUR m)", 40, "=B2*(1+Inputs!$B$3)", "=C2*(1+Inputs!$B$3)"), ("Lyon (USD m)", *[f"={c}2*Inputs!$B$2" for c in "BCD"]),
                       ("Boston (USD m)", 70, "=B4*(1+Inputs!$B$3)", "=C4*(1+Inputs!$B$3)"), ("Group (USD m)", *[f"={c}3+{c}4" for c in "BCD"])], Summary=[("Group sales 2028 (USD m)", "=Group!D5")])


def loop_on_purpose():
    """Interest on the average cash balance: a circle, with iteration switched on and a line that says so."""
    wb = book(Inputs=[("Input", "Value"), ("Interest on cash", 0.03), ("Cash flow before interest", 50), ("Interest is earned on average cash: iterative calculation is switched on for this",)],
              Cash=[("GBP m", 2026, 2027, 2028), ("Opening cash", 100, "=B5", "=C5"), ("Cash flow before interest", *["=Inputs!$B$3"] * 3), ("Interest on average cash", *[f"=AVERAGE({c}2,{c}5)*Inputs!$B$2" for c in "BCD"]),
                    ("Closing cash", *[f"=SUM({c}2:{c}4)" for c in "BCD"])], Summary=[("Closing cash 2028", "=Cash!D5")])
    wb.calculation.iterate, wb.calculation.iterateCount, wb.calculation.iterateDelta = True, 200, 0.0001
    return wb


def tracker():
    """A list with a few sums: not a model."""
    rows = [(f"INV-{n:03d}", dt.date(2026, 1 + n % 9, 3 + n % 20), ["Rent", "Fuel", "Repairs"][n % 3], 120 + 7 * n, "Yes" if n % 4 else "No") for n in range(1, 31)]
    return book(Invoices=[("Number", "Date", "Type", "Amount", "Paid"), *rows, ("Total", None, None, "=SUM(D2:D31)")],
                By_type=[("Type", "Amount", "Share"), *[(t, f'=SUMIF(Invoices!C2:C31,A{r},Invoices!D2:D31)', f"=B{r}/$B$5") for r, t in enumerate(("Rent", "Fuel", "Repairs"), 2)], ("Total", "=SUM(B2:B4)", "=SUM(C2:C4)")])


def real_dates():
    """Payment dates that follow the contract and not a rhythm; a first and a fifth of the month among them."""
    days = [dt.date(2026, 1, 5), dt.date(2026, 2, 20), dt.date(2026, 5, 3), dt.date(2026, 9, 17), dt.date(2026, 12, 1)]
    return book(Payments=[("Milestone", "Date", "Share", "Amount (USD m)"), *[(n, d, s, f"=C{r}*Inputs!$B$2") for r, (n, d, s) in enumerate(zip(("Signing", "Permit", "Foundations", "Roof", "Handover"), days, (.1, .2, .3, .3, .1)), 2)],
                          ("Total", None, "=SUM(C2:C6)", "=SUM(D2:D6)")], Inputs=[("Input", "Value"), ("Contract price (USD m)", 48)])


def scales_named():
    """Millions and thousands in one book, each named, and converted where they meet."""
    return book(Inputs=[("Input", "Value"), ("Price of a room night (USD)", 140), ("Rooms", 220), ("Occupancy", 0.71)],
                Hotel=[("", 2026, 2027, 2028), ("Room revenue (USD 000)", *["=Inputs!$B$2*Inputs!$B$3*Inputs!$B$4*365/1000"] * 3), ("Staff (USD 000)", -3900, -4000, -4100), ("Profit (USD 000)", *[f"={c}2+{c}3" for c in "BCD"]),
                       ("Profit (USD m)", *[f"={c}4/1000" for c in "BCD"])], Summary=[("Profit 2028 (USD m)", "=Hotel!D5")])


SOUND = {f.__name__: f for f in (small, monthly_actuals, quiet_year, whole_number_rates, fast_growth, average_interest, helper_row, special_tax, two_currencies, loop_on_purpose, tracker, real_dates, scales_named, lender_case)}
SOUND.update({f"plan_{n}": (lambda f=f: f().wb) for n, f in TRADES.items()})


# ------------------------------------------------------------------------------------------------ no fault, at most a question
def override_with_a_comment():
    wb = lender_case()
    wb["Model"]["E6"] = -700
    wb["Model"]["E6"].comment = Comment("Override: signed supplier contract for 2028, replaces the ratio", "Finance")
    return wb


def override_in_the_label():
    p = bakery()
    p.m.insert_cols(6)
    p.m[p.cell("result", 1)], p.m["F3"] = 700, "2027 : valeur retraitée, montant réel du contrat"
    return p.wb


def either_way():
    """A row with two formulas that differ, and nothing that says which is right."""
    return book(Model=[("USD m", 2026, 2027, 2028), ("Orders", 50, 55, 61), ("Deliveries", None, "=B2*0.9", "=D2*0.9"), ("Stock value", 5, 6, 7), ("Cash cost", *[f"=-{c}2*0.4" for c in "BCD"]), ("Left", *[f"={c}2+{c}5" for c in "BCD"])])


NOTED = {f.__name__: f for f in (override_with_a_comment, override_in_the_label, either_way)}


# ------------------------------------------------------------------------------------------------ reading the findings
def check(tmp_path, wb: Workbook, name="Model.xlsx") -> list:
    """What shake.check finds in the workbook, saved the way openpyxl saves it."""
    from engines.sheets import shake
    p = Path(tmp_path) / name
    wb.save(p)
    return shake.check(str(p))[0]


def told(found: list) -> list:
    return [f"{f['where']} [{f['rule']}] {f['message'][:160]}" for f in found]


def at(found: list, sheet: str, *cells) -> list:
    """The findings that name one of these cells."""
    want = {f"{sheet}!{c}" for c in cells}
    return [f for f in found if str(f["where"]).replace("'", "") in want]


def same_formula(a, b) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, str) or isinstance(b, str):
        def flat(x):
            return re.sub(r"[\s$']", "", str(x)).upper()
        return flat(a) == flat(b)
    return abs(a - b) <= 1e-9 * max(1, abs(b))


def repaired(f: dict) -> object:
    """What the finding wants in the cell: a formula or a value."""
    fix = f.get("fix") or {}
    return fix.get("formula", fix.get("value"))


def recalculated(path) -> Workbook:
    """The values LibreOffice works out for a workbook file."""
    from engines.sheets import qa
    vals, why = qa.values_or_why(str(path))
    assert vals is not None, why
    return vals


def stored(src: Path, out: Path, changes: dict | None = None) -> Path:
    """The file as LibreOffice saves it, with its values in it, and some of those values changed by hand: {(sheet, cell): number}."""
    vals, wb = recalculated(src), load_workbook(src)
    wb.save(out)
    order = {ws.title: k for k, ws in enumerate(wb.worksheets, 1)}
    with zipfile.ZipFile(out) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    for ws in wb.worksheets:
        name = f"xl/worksheets/sheet{order[ws.title]}.xml"
        x = parts[name].decode("utf-8")
        for row in ws.iter_rows():
            for c in row:
                if c.data_type != "f":
                    continue
                v = (changes or {}).get((ws.title, c.coordinate), vals[ws.title][c.coordinate].value)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    x = re.sub(rf'(<c r="{c.coordinate}"[^>]*>)(<f>[^<]*</f>)<v\s*/?>(?:</v>)?', lambda m: f"{m[1]}{m[2]}<v>{v!r}</v>", x)
        parts[name] = x.encode("utf-8")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in parts.items():
            z.writestr(n, data)
    return out
