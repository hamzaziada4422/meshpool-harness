"""Three small invented models with live formulas and the first tab a good writer would ask for: a loan and its cases, 13 weeks of
cash, and a purchase in Arabic. Used by tests/test_summary_tab.py and to draw the pictures in docs/plan/finance/pages."""
from openpyxl import Workbook
from openpyxl.styles import Border, Font, Side

BLUE, BOLD, UNDER = Font(name="Calibri", color="0000FF"), Font(name="Calibri", bold=True), Border(bottom=Side(style="thin"))
X, M, P = '0.00"x"', "#,##0.0;(#,##0.0);0.0", "0.0%"


def sheet(wb, name, heads, rows, widths, rtl=False):
    """rows: (label, [cells], number format, source); a typed number is an input in blue."""
    ws = wb.create_sheet(name)
    ws.append([name])
    ws.append([])
    ws.append(heads)
    ws["A1"].font = Font(name="Calibri", bold=True, size=14)
    for c in ws[3]:
        c.font, c.border = BOLD, UNDER
    for label, cells, fmt, *source in rows:
        ws.append([label, *cells, *source])
        for c in ws[ws.max_row][1:1 + len(cells)]:
            c.number_format = fmt
            if isinstance(c.value, (int, float)):
                c.font = BLUE
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes, ws.sheet_view.rightToLeft = "B4", rtl or None
    return ws


def book():
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def lending():
    wb = book()
    sheet(wb, "Inputs", ["Input", "Value", "Source"], [
        ("Loan at closing, EUR million", [40.0], M, "Term sheet draft, 3 December 2026"),
        ("Repaid each year, EUR million", [2.0], M, "Term sheet draft, 3 December 2026"),
        ("Years repaid by the sale", [3], "0", "Sale at the end of 2030, first repayment 2028"),
        ("Euribor and margin", [0.0675], "0.00%", "Euribor 2.50% on 1 December 2026, margin 4.25%"),
        ("Least cover", [1.2], X, "Term sheet draft, clause 9"),
        ("Rent in 2030, EUR million", [11.9], M, "Rent roll, November 2026"),
        ("Running costs in 2030, EUR million", [6.82], M, "Talmere accounts 2025, up 2% a year"),
        ("Reserve, EUR million", [4.0], M, "To be signed: paid in by the end of 2029"),
        ("Valuation, low end, EUR million", [58.0], M, "Hartwell report, November 2026"),
        ("Cost of a sale", [0.05], P, "Hartwell report, page 31"),
        ("Interest unpaid at the sale, EUR million", [0.86], M, "Assumed: four and a half months"),
        ("Most the fund may lose, EUR million", [8.0], M, "Fund rules, section 4: 1% of the fund"),
    ], {"A": 40, "B": 12, "C": 52})
    cases = ["B", "C", "D", "E"]
    f = lambda t: [t.replace("#", c) for c in cases]                                         # noqa: E731
    sheet(wb, "Cases", ["2030, EUR million", "Base", "Rents fall 20%", "Tenant leaves", "Tenant leaves, forced sale", "Source"], [
        ("Change in rent", [0.0, -0.2, -0.45, -0.45], P, "Rent roll: the largest tenant pays 45%"),
        ("Change in the value", [0.0, -0.2, -0.4, -0.4], P, "Hartwell report, page 28"),
        ("Discount for selling within six months", [0.0, 0.0, 0.0, 0.171], P, "Hartwell report, page 33"),
        ("Rent", f("=Inputs!$B$9*(1+#4)"), M),
        ("Cash after running costs", f("=#7-Inputs!$B$10"), M),
        ("Interest and repayment", f("=Inputs!$B$4*Inputs!$B$7+Inputs!$B$5"), M),
        ("Cover before the reserve", f("=#8/#9"), X),
        ("Cover with the reserve", f("=(#8+Inputs!$B$11)/#9"), X),
        ("Sale after costs", f("=Inputs!$B$12*(1+#5)*(1-#6)*(1-Inputs!$B$13)"), M),
        ("Loan and unpaid interest", f("=Inputs!$B$4-Inputs!$B$5*Inputs!$B$6+Inputs!$B$14"), M),
        ("Loss on the loan", f("=MAX(0,#13-#12)"), M),
    ], {"A": 38, "B": 12, "C": 12, "D": 12, "E": 14, "F": 44})
    return wb, {
        "title": "Lend €40 million to Talmere with a €4.0 million reserve: we lose money only if the largest tenant leaves",
        "about": "Talmere Cold Storage, € million, model of 11 December 2026. The hard year is 2030, when the largest lease ends.",
        "decisions": [
            {"question": "Do we lend €40 million?", "answer": "Approve, senior and secured on all six stores", "why": "The lowest valuation repays the loan in full, and the worst case stays inside what the fund may lose"},
            {"question": "On what condition?", "answer": "A €4.0 million reserve, paid in by the end of 2029", "why": "Without it cover in 2030 is 1.08x, under the 1.20x we ask for"}],
        "cases": {"columns": ["Base", "Rents fall 20%", "Tenant leaves", "Tenant leaves, forced sale"], "rows": [
            {"label": "Cover before the reserve", "cells": "Cases!B10:E10", "limit": "Inputs!B8", "test": ">="},
            {"label": "Cover with the reserve", "cells": "Cases!B11:E11", "limit": "Inputs!B8", "test": ">="},
            {"label": "Sale after costs", "cells": "Cases!B12:E12"},
            {"label": "Loss on the loan", "cells": "Cases!B14:E14", "limit": "Inputs!B15", "test": "<="}]},
        "side": [{"head": "Terms", "lines": ["4.25% over Euribor and a 1.50% fee, €2.0 million repaid each year", "The largest tenant says in writing whether it will renew, before the money moves"]},
                 {"head": "If it goes wrong", "lines": ["The largest tenant leaves in 2030 and we sell within six months", "Cover under 1.20x stops payments to the owner"]}],
        "charts": [
            {"title": "The reserve carries 2030 unless the largest tenant leaves", "kind": "column", "categories": ["Base", "Rents fall 20%", "Tenant leaves"], "limit": "Inputs!B8", "limit_name": "Least cover",
             "series": [{"name": "Before the reserve", "values": "Cases!B10:D10"}, {"name": "With the reserve", "values": "Cases!B11:D11"}]},
            {"title": "Only losing the tenant costs us money, € million", "kind": "column", "categories": "Cases!B3:E3", "series": [{"name": "Loss on the loan", "values": "Cases!B14:E14"}], "limit": "Inputs!B15", "limit_name": "Most the fund may lose"}]}


def treasury():
    wb = book()
    sheet(wb, "Inputs", ["Input", "Value", "Source"], [
        ("Cash at the start, $ million", [17.0], M, "Bank statements, 11 December 2026"),
        ("Cash floor, $ million", [8.0], M, "Treasury policy, section 3"),
        ("Draw on the credit line, $ million", [10.0], M, "Proposed"),
        ("Week of the draw", [6], "0", "Proposed: 8 February"),
        ("Rise in the dollar", [0.05], P, "Assumed: the largest quarterly move since 2021"),
        ("Owed by Orbel in week 9, $ million", [3.24], M, "Receivables list, 11 December 2026"),
        ("Weeks Orbel pays late", [2], "0", "Its average delay in 2026"),
    ], {"A": 38, "B": 12, "C": 48})
    end = [18.2, 17.1, 15.4, 16.0, 13.8, 11.9, 9.6, 7.4, 6.1, 8.8, 10.2, 12.4, 13.0]
    usd = [2.1, 2.0, 2.2, 1.9, 2.1, 2.0, 2.1, 2.0, 2.0, 1.9, 2.0, 1.8, 2.0]
    net = [round(b - a, 2) for a, b in zip([17.0, *end], end)]
    other = [6.4, 6.1, 6.8, 5.7, 6.9, 6.3, 6.6, 6.5, 6.2, 5.9, 6.0, 5.8, 6.1]
    cols = [chr(66 + i) for i in range(13)]
    f = lambda t: [t.replace("#", c).replace("@", chr(ord(c) - 1)).replace("%n", str(i + 1)) for i, c in enumerate(cols)]     # noqa: E731
    w = {"A": 40, **{c: 7.5 for c in cols}, "O": 34}
    sheet(wb, "Flows", ["$ million", *[f"W{i}" for i in range(1, 14)], "Source"], [
        ("Received from customers, without Orbel", [round(n + u + o - (3.24 if i == 8 else 0), 2) for i, (n, u, o) in enumerate(zip(net, usd, other))], M, "Receivables list and order book"),
        ("Paid in dollars", usd, M, "Purchase orders"),
        ("Paid in our own currency", other, M, "Payables list and payroll"),
    ], w)
    sheet(wb, "Cash", ["Cash at the end of each week", *[f"W{i}" for i in range(1, 14)]], [
        ("Net flow without Orbel", f("=Flows!#4-Flows!#5-Flows!#6"), M),
        ("Orbel pays on time", f("=IF(%n=9,Inputs!$B$9,0)"), M),
        ("Orbel pays late", f("=IF(%n=9+Inputs!$B$10,Inputs!$B$9,0)"), M),
        ("Draw", f("=IF(%n=Inputs!$B$7,Inputs!$B$6,0)"), M),
        ("Dollar costs more", f("=-Flows!#5*Inputs!$B$8"), M),
        ("Without a draw", ["=Inputs!$B$4+B4+B5"] + f("=@9+#4+#5")[1:], M),
        ("Forecast, with the draw", ["=Inputs!$B$4+B4+B5+B7"] + f("=@10+#4+#5+#7")[1:], M),
        ("Dollar up 5%", ["=Inputs!$B$4+B4+B5+B7+B8"] + f("=@11+#4+#5+#7+#8")[1:], M),
        ("Orbel pays late", ["=Inputs!$B$4+B4+B6+B7"] + f("=@12+#4+#6+#7")[1:], M),
        ("Both", ["=Inputs!$B$4+B4+B6+B7+B8"] + f("=@13+#4+#6+#7+#8")[1:], M),
    ], {k: v for k, v in w.items() if k != "O"})
    sheet(wb, "Lowest", ["Lowest cash, $ million", "Forecast", "Dollar up 5%", "Orbel pays late", "Both"], [
        ("Without a draw", ["=MIN(Cash!G9:N9)", "=MIN(Cash!G11:N11)-Inputs!$B$6", "=MIN(Cash!G12:N12)-Inputs!$B$6", "=MIN(Cash!G13:N13)-Inputs!$B$6"], M),
        ("With the draw", ["=MIN(Cash!G10:N10)", "=MIN(Cash!G11:N11)", "=MIN(Cash!G12:N12)", "=MIN(Cash!G13:N13)"], M),
        ("Weeks under the floor without a draw", ['=COUNTIF(Cash!B9:N9,"<"&Inputs!$B$5)'], "0"),
    ], {"A": 38, **{c: 14 for c in "BCDE"}})
    return wb, {
        "title": "Draw $10 million of the credit line in week 6: without it, cash is under the floor in weeks 8 and 9",
        "about": "13-week cash forecast, $ million, 11 December 2026",
        "decisions": [{"question": "How do we cover the dip?", "answer": "Draw $10 million of the credit line in week 6 and repay it in week 14", "why": "It costs least of the three ways, is ready in two days, and the floor holds in every case"}],
        "outputs": [{"label": "Lowest cash without a draw", "cell": "Lowest!B4", "limit": "Inputs!B5", "test": ">=", "note": "Week 9 of the forecast"},
                    {"label": "Lowest cash with it, worst case", "cell": "Lowest!E5", "limit": "Inputs!B5", "test": ">=", "note": "Orbel pays two weeks late and the dollar rises 5%"},
                    {"label": "Weeks under the floor without a draw", "cell": "Lowest!B6", "note": "Weeks 8 and 9"}],
        "cases": {"columns": ["Forecast", "Dollar up 5%", "Orbel pays late", "Both"], "rows": [
            {"label": "Lowest cash without a draw", "cells": "Lowest!B4:E4", "limit": "Inputs!B5", "test": ">="},
            {"label": "Lowest cash with the draw", "cells": "Lowest!B5:E5", "limit": "Inputs!B5", "test": ">="}]},
        "charts": [{"title": "Cash falls under its floor in week 8 without a draw, $ million", "kind": "line", "categories": "Cash!B3:N3", "limit": "Inputs!B5", "limit_name": "Floor",
                    "series": [{"name": "With the draw", "values": "Cash!B10:N10"}, {"name": "Without a draw", "values": "Cash!B9:N9"}]},
                   {"title": "With the draw the floor holds in every case, $ million", "kind": "column", "categories": "Lowest!B3:E3", "limit": "Inputs!B5", "limit_name": "Floor",
                    "series": [{"name": "Lowest cash", "values": "Lowest!B5:E5"}]}],
        "side": [{"head": "To approve", "lines": ["Draw $10 million on 8 February, and tell the bank by 5 February"]},
                 {"head": "Worst case", "lines": ["Cash is $11.9 million in week 9, still above the floor"]}]}


def arabic():
    wb = book()
    sheet(wb, "المدخلات", ["المدخل", "القيمة", "المصدر"], [
        ("سعر الشراء، مليون ريال", [120.0], M, "عرض البائع، 2 ديسمبر 2026"),
        ("صافي الإيجار السنوي، مليون ريال", [9.5], M, "كشف الإيجارات، نوفمبر 2026"),
        ("العائد المستهدف", [0.09], P, "سياسة الاستثمار، البند 5"),
    ], {"A": 36, "B": 12, "C": 40}, rtl=True)
    f = lambda t: [t.replace("#", c) for c in "BCD"]                                         # noqa: E731
    sheet(wb, "الحالات", ["مليون ريال", "الأساس", "تراجع الإيجار 10%", "مغادرة المستأجر", "المصدر"], [
        ("التغير في الإيجار", [0.0, -0.1, -0.42], P, "كشف الإيجارات: المستأجر الأكبر يدفع 42%"),
        ("قيمة البيع بعد خمس سنوات", [146.3, 136.0, 110.8], M, "تقرير التقييم، نوفمبر 2026"),
        ("الشراء", f("=-المدخلات!$B$4"), M),
        *[(f"السنة {i}", f("=المدخلات!$B$5*(1+#4)"), M) for i in range(1, 5)],
        ("السنة 5 مع البيع", f("=المدخلات!$B$5*(1+#4)+#5"), M),
        ("العائد السنوي", f("=IRR(#6:#11)"), P),
        ("ما نسترده فوق سعر الشراء", f("=SUM(#6:#11)"), M),
    ], {"A": 34, "B": 14, "C": 18, "D": 18, "E": 40}, rtl=True)
    return wb, {
        "title": "نوصي بشراء مستودعات الواحة بمبلغ 120 مليون ريال: العائد المتوقع {{الحالات!B12}} سنويا، ولا نخسر رأس المال في أسوأ حالة",
        "about": "مستودعات الواحة، مليون ريال، نموذج 11 ديسمبر 2026، على خمس سنوات",
        "decisions": [{"question": "هل نشتري مستودعات الواحة؟", "answer": "نشتري بسعر لا يتجاوز 120 مليون ريال", "why": "العائد فوق هدفنا في حالتين من ثلاث، ونسترد أكثر مما ندفع في كل حالة"}],
        "cases": {"columns": ["الأساس", "تراجع الإيجار 10%", "مغادرة المستأجر"], "rows": [
            {"label": "العائد السنوي", "cells": "الحالات!B12:D12", "limit": "المدخلات!B6", "test": ">="},
            {"label": "قيمة البيع", "cells": "الحالات!B5:D5"},
            {"label": "ما نسترده فوق سعر الشراء", "cells": "الحالات!B13:D13"}]},
        "side": [{"head": "شروط الشراء", "lines": ["تجديد عقد المستأجر الأكبر قبل التوقيع", "تقرير فني خال من عيوب في الأسقف"]},
                 {"head": "أسوأ حالة", "lines": ["يغادر المستأجر الأكبر سنة 2029", "نحتفظ باحتياطي 6 ملايين ريال لهذه الحالة"]}],
        "charts": [{"title": "العائد دون هدفنا في حالة واحدة", "kind": "column", "categories": "الحالات!B3:D3", "limit": "المدخلات!B6", "limit_name": "الهدف", "series": [{"name": "العائد السنوي", "values": "الحالات!B12:D12"}]},
                   {"title": "نسترد أكثر مما ندفع في كل حالة، مليون ريال", "kind": "column", "categories": "الحالات!B3:D3", "series": [{"name": "فوق سعر الشراء", "values": "الحالات!B13:D13"}]}]}


ALL = {"lending": lending, "treasury": treasury, "arabic": arabic}
