"""A stand-in company workbook template (Calibri, navy headers, dark-blue inputs, purple links) for the style test."""
import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
wb = Workbook(); ws = wb.active; ws.title = "Cover"
ws["A1"] = "Company financial model"; ws["A1"].font = Font(name="Calibri", size=16, bold=True, color="1F3864")
ws2 = wb.create_sheet("Assumptions")
ws2["A1"] = "Assumptions"; ws2["A1"].font = Font(name="Calibri", size=16, bold=True, color="1F3864")
ws2["A3"] = "Driver"; ws2["B3"] = "Value"
for c in ("A3", "B3"):
    ws2[c].font = Font(name="Calibri", size=11, bold=True, color="FFFFFF"); ws2[c].fill = PatternFill("solid", start_color="203864", end_color="203864")
for i, (k, v, f) in enumerate([("Growth", 0.1, "0.0%"), ("Margin", 0.2, "0.0%"), ("Revenue", 1000, "#,##0;(#,##0)"), ("Multiple", 8, '0.0"x"')]):
    ws2[f"A{4+i}"] = k; ws2[f"A{4+i}"].font = Font(name="Calibri", size=11)
    ws2[f"B{4+i}"] = v; ws2[f"B{4+i}"].number_format = f; ws2[f"B{4+i}"].font = Font(name="Calibri", size=11, color="1F4E79")
ws3 = wb.create_sheet("Calc")
ws3["A1"] = "Calculations"; ws3["A1"].font = Font(name="Calibri", size=16, bold=True, color="1F3864")
ws3["A3"] = "Revenue"; ws3["B3"] = "=Assumptions!B6"; ws3["B3"].font = Font(name="Calibri", size=11, color="7030A0")
ws3["A4"] = "Next year"; ws3["B4"] = "=B3*(1+Assumptions!B4)"; ws3["B4"].font = Font(name="Calibri", size=11, color="000000"); ws3["B4"].number_format = "#,##0;(#,##0)"
for w in wb.worksheets:
    w.sheet_view.showGridLines = False; w.column_dimensions["A"].width = 34
wb.save(sys.argv[1])
