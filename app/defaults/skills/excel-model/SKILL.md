---
name: excel-model
description: Build or update an Excel model (budget, forecast, pricing, unit economics) with live formulas, clear inputs and a check that every formula calculates.
---

# Excel model

0. A workbook is attached or named, or the user wants a company's look: follow skill `excel-model-edit` (excel_map first, edit a copy, report which outputs moved). Use the company template's style when one is given (excel_style, excel_restyle); add conditional formatting only where it carries a signal (check flags, sensitivity grids, variance columns, thresholds). Unsure which tool fits? `office_find`.
1. Find the inputs. Read any files the user named (Excel, CSV, PDF) with read_file or read_document. Ask one question only if a number that drives the whole model is missing; otherwise state your assumption.
2. Plan the workbook before building it:
   - An Inputs sheet with every assumption in its own labeled cell, units in the label.
   - Calculation sheets that only reference inputs and other calculations, never typed numbers.
   - A Summary sheet with the answers the user asked for and a small chart if it helps.
3. Build it with make_spreadsheet (Meshpool's sheets engine), describing the sheets, rows, columns and formulas you planned. To update an existing workbook, say which file and which cells change.
4. Check the result: read the new file back, confirm totals tie out and no cell shows an error such as #REF! or #DIV/0!. Then run excel_audit (in the company template's colours when one was used) and check_workbook.
5. Reply with where the file is, the three or four numbers that matter, and the assumptions the user should check.
