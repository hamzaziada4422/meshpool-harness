"""Workbooks that are right as they stand: what the person asked for and a function that fills an openpyxl Workbook.
The rules of engines/forge/validate_xlsx.py and the end check (meshpool_harness/office_finish.py) must send none of
them back (tests/test_good_work_passes_0052.py). Typed numbers are blue, as the house style has it."""
from datetime import date

from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName

BLUE = Font(color="FF0000FF")
BOLD = Font(bold=True)


def _table(ws, rows, fmt=None, freeze=True):
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = BOLD
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                c.font = BLUE
            if fmt and c.column_letter in fmt:
                c.number_format = fmt[c.column_letter]
    if freeze:
        ws.freeze_panes = "A2"


MONEY = "£#,##0.00"
WHOLE = "£#,##0"


def household_budget(wb):
    ws = wb.active
    ws.title = "Budget"
    _table(ws, [["Item", "Planned (£)", "Spent (£)", "Left (£)", "Source"],
                ["Rent", 1450, 1450, "=B2-C2", "Rent agreement"],
                ["Council tax", 162, 162, "=B3-C3", "Bill, April 2026"],
                ["Food", 520, 487.4, "=B4-C4", "Our own estimate"],
                ["Travel", 180, 201.3, "=B5-C5", "Our own estimate"],
                ["Savings", 300, 300, "=B6-C6", "Our own plan"],
                ["Total", "=SUM(B2:B6)", "=SUM(C2:C6)", "=SUM(D2:D6)", None]],
           {"B": MONEY, "C": MONEY, "D": MONEY})


def household_year(wb):
    ws = wb.active
    ws.title = "Family budget"
    months = ["January", "February", "March", "April", "May", "June"]
    rows = [["£ a month"] + months + ["Total", "Source"]]
    for i, (n, v, s) in enumerate([("Pay", 3900, "Payslip"), ("Rent", 1450, "Rent agreement"), ("Food", 520, "Our estimate"),
                                   ("Travel", 180, "Our estimate")], 2):
        rows.append([n] + [v] * 6 + [f"=SUM(B{i}:G{i})", s])
    rows.append(["Left over"] + [f"={c}2-SUM({c}3:{c}5)" for c in "BCDEFG"] + ["=SUM(B6:G6)", None])
    _table(ws, rows, {c: WHOLE for c in "BCDEFGH"})


def office_move(wb):
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Office move budget", None])
    ws.append(["Total with reserve (£)", "=Budget!E8"])
    ws.append(["Target (£)", 65000])
    ws.append(["Under the target (£)", "=B3-B2"])
    ws["B3"].font = BLUE
    ws["C3"] = "Target given by Helen Harlow"
    for r in (2, 3, 4):
        ws[f"B{r}"].number_format = WHOLE
    b = wb.create_sheet("Budget")
    _table(b, [["Item", "Quantity", "Unit", "Unit price (£)", "Cost (£)", "Source"],
               ["Removal firm", 1, "job", 9600, "=B2*D2", "Quote, Crown Removals"],
               ["Desks", 40, "desk", 420, "=B3*D3", "Price list, February 2026"],
               ["Network", 1, "job", 14500, "=B4*D4", "Assumption: price per desk of the last move"],
               ["Crates", 120, "crate", 3.5, "=B5*D5", "Quote, Crown Removals"],
               ["Subtotal", None, None, None, "=SUM(E2:E5)", None],
               ["Reserve", 0.15, "of subtotal", None, "=B7*E6", "Assumption: 15% for surprises"],
               ["Total", None, None, None, "=E6+E7", None]], {"D": MONEY, "E": MONEY, "B": "General"})
    b["B7"].number_format = "0%"
    c = wb.create_sheet("Checks")
    c.append(["Check", "Result"])
    c.append(["The lines add up to the subtotal", '=IF(ABS(SUM(Budget!E2:E5)-Budget!E6)<0.01,"OK","CHECK")'])
    c.append(["The summary shows the same total", '=IF(ABS(B2_TOTAL-Budget!E8)<0.01,"OK","CHECK")'.replace("B2_TOTAL", "Summary!B2")])
    c.append(["The total is within the target", '=IF(Summary!B2<=Summary!B3,"OK","CHECK")'])


def timesheet(wb):
    ws = wb.active
    ws.title = "Timesheet"
    _table(ws, [["Day", "Start (hour)", "End (hour)", "Break (hours)", "Hours worked", "Overtime (hours)"]]
           + [[d, s, e, 0.5, f"=C{i}-B{i}-D{i}", f"=MAX(0,E{i}-$I$1)"]
              for i, (d, s, e) in enumerate([("Monday", 8, 17), ("Tuesday", 8.5, 17), ("Wednesday", 8, 18), ("Thursday", 9, 17),
                                             ("Friday", 8, 16)], 2)]
           + [["Total", None, None, None, "=SUM(E2:E6)", "=SUM(F2:F6)"]], {c: "0.00" for c in "BCDEF"})
    ws["H1"], ws["I1"] = "Normal day (hours)", 8
    ws["I1"].font = BLUE


def contract_list(wb):
    ws = wb.active
    ws.title = "Contracts"
    _table(ws, [["Supplier", "Ends", "Cost a year (£)", "Ends in 2026?"]]
           + [[n, date(*d), v, f'=IF(B{i}<=DATE(2026,12,31),"Yes","No")']
              for i, (n, d, v) in enumerate([("Cleaning", (2026, 6, 30), 24000), ("Coffee", (2027, 3, 31), 3100)], 2)],
           {"B": "d mmm yyyy", "C": WHOLE})


def office_move_counted(wb):
    """The checks are answered TRUE or FALSE and the master counts them, as a real model's budget had it."""
    office_move(wb)
    del wb["Checks"]
    c = wb.create_sheet("Checks")
    c.append(["Check", "Result"])
    c.append(["The lines add up to the subtotal", "=ABS(SUM(Budget!E2:E5)-Budget!E6)<1"])
    c.append(["The summary shows the same total", "=ABS(Summary!B2-Budget!E8)<1"])
    c.append(["Checks passed", "=COUNTIF(B2:B3,TRUE)"])
    c.append(["Checks run", "=COUNTA(B2:B3)"])
    c.append(["Master flag", '=IF(B4=B5,"ALL CHECKS PASS","CHECK FAILED")'])
    wb.defined_names["MasterCheck"] = DefinedName("MasterCheck", attr_text="Checks!$B$6")


def guest_list(wb):
    ws = wb.active
    ws.title = "Guests"
    _table(ws, [["Name", "Side", "Guests", "Coming", "Table"], ["Amira Said", "Bride", 2, "Yes", 1], ["Tom Reed", "Groom", 1, "Yes", 2],
                ["Lina Farouk", "Bride", 4, "No", None], ["Omar Aziz", "Groom", 2, "Yes", 2]])
    ws["G1"], ws["H1"] = "People coming", '=SUMIF(D2:D5,"Yes",C2:C5)'


def stock_list(wb):
    ws = wb.active
    ws.title = "Stock"
    _table(ws, [["Product", "In stock (units)", "Order below (units)", "Unit cost (£)", "Value (£)", "Order now?"]]
           + [[n, q, m, p, f"=B{i}*D{i}", f'=IF(B{i}<C{i},"Yes","No")']
              for i, (n, q, m, p) in enumerate([("Rose, red", 120, 50, 0.9), ("Tulip, white", 30, 40, 0.6), ("Vase, small", 14, 10, 4.2)], 2)]
           + [["Total", None, None, None, "=SUM(E2:E4)", None]], {"D": MONEY, "E": MONEY})


def invoice_list(wb):
    ws = wb.active
    ws.title = "Invoices"
    _table(ws, [["Invoice", "Customer", "Net (£)", "VAT (£)", "Gross (£)", "Paid"]]
           + [[f"2026-{i:03}", n, v, f"=ROUND(C{i}*$I$1,2)", f"=C{i}+D{i}", "Yes" if i % 2 else "No"]
              for i, (n, v) in enumerate([("Kestrel Foods", 3090), ("Harlow & Reed", 1850), ("Marlowe", 640.5)], 2)]
           + [["Total", None, "=SUM(C2:C4)", "=SUM(D2:D4)", "=SUM(E2:E4)", None]], {c: MONEY for c in "CDE"})
    ws["H1"], ws["I1"] = "VAT rate", 0.2
    ws["I1"].font, ws["I1"].number_format = BLUE, "0%"


def grades(wb):
    ws = wb.active
    ws.title = "Grades"
    _table(ws, [["Student", "Test 1 (%)", "Test 2 (%)", "Project (%)", "Mark (%)", "Pass"]]
           + [[n, a, b, p, f"=AVERAGE(B{i}:D{i})", f'=IF(E{i}>=$I$1,"Yes","No")']
              for i, (n, a, b, p) in enumerate([("Adam", 71, 64, 80), ("Beth", 55, 47, 41), ("Cara", 90, 88, 95)], 2)],
           {"E": "0.0"})
    ws["H1"], ws["I1"] = "Pass mark (%)", 50
    ws["I1"].font = BLUE


def trip_budget(wb):
    ws = wb.active
    ws.title = "Trip budget"
    _table(ws, [["Item", "People", "Price each (€)", "Total (€)", "Source"], ["Train", 4, 89, "=B2*C2", "Railway site, 3 March"],
                ["Hotel, three nights", 4, 210, "=B3*C3", "Booking 4471"], ["Food", 4, 120, "=B4*C4", "Our estimate"],
                ["Total", None, None, "=SUM(D2:D4)", None], ["Each person pays", None, None, "=D5/B2", None]],
           {"C": "€#,##0.00", "D": "€#,##0.00"})


def arabic_budget(wb):
    ws = wb.active
    ws.title = "الميزانية"
    ws.sheet_view.rightToLeft = True
    _table(ws, [["البند", "المخطط (جنيه)", "المصروف (جنيه)", "المتبقي (جنيه)", "المصدر"],
                ["الإيجار", 9000, 9000, "=B2-C2", "عقد الإيجار"], ["الطعام", 6000, 5400, "=B3-C3", "تقدير الأسرة"],
                ["المواصلات", 1500, 1720, "=B4-C4", "تقدير الأسرة"],
                ["الإجمالي", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)", None]], {c: "#,##0" for c in "BCD"})


BOOKS = {
    "household budget": ("make a household budget for March in Excel", household_budget),
    "household budget by month": ("make a family budget for the first half of the year in Excel", household_year),
    "office move": ("Make an Excel budget for the office move, 40 people, about 65k pounds", office_move),
    "office move, checks counted": ("Make an Excel budget for the office move, 40 people, about 65k pounds", office_move_counted),
    "contract list": ("make a list of our supplier contracts in Excel", contract_list),
    "timesheet": ("make a timesheet for this week in Excel", timesheet),
    "guest list": ("make a wedding guest list in Excel", guest_list),
    "stock list": ("make a stock list for the shop in Excel", stock_list),
    "invoice list": ("make a list of our invoices with VAT in Excel", invoice_list),
    "grades": ("make a grade sheet for my class in Excel", grades),
    "trip budget": ("make a budget for our trip to Lyon in Excel, four people", trip_budget),
    "Arabic household budget": ("اعمل ميزانية شهرية للبيت في إكسل", arabic_budget),
}
