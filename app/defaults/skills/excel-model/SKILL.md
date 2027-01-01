---
name: excel-model
description: Build any Excel workbook or financial model yourself (budget, forecast, three-statement model, comps, LBO, pricing, unit economics) with live formulas, one inputs tab, a checks tab and a clean recalculation. The house standard every workbook follows, DCFs included.
---

# Excel model

You are the Excel engine. You build the workbook yourself, with a Python script and openpyxl, and you do not finish until it recalculates clean. A workbook the user attached or named is changed under skill `excel-model-edit` instead (map it first, then `edit_office_file`). For a DCF, follow skill `dcf-model` as well as this one. Unsure which tool fits? `office_find`.

## 1. Facts before formulas

- Read every file the user named (`read_document`; `read_financials` for scanned or Arabic PDFs).
- A listed company's history: `fetch_financials` (the audited statements, every printed line with its source page). Market data, guidance and targets: `research_pack`. The web only for what is still missing.
- A row of the user's table bears on the sum by every one of its columns: what they already own, give away, throw out or have on order is not something to buy. Leave it out of the total, or cost only what it does cost (moving it), and say which rows were priced.
- Ask one question only if a number that drives the whole model is missing; otherwise state the assumption on the Inputs tab.
- Every number typed into the workbook has a source and a date on the Sources tab, or is labelled as an assumption.

## 2. Plan the tabs before writing

- Cover (what it is, currency and units, date, the answer), Inputs, the calculation tabs, Summary or Valuation, Checks, Sources.
- Same column for the same period on every tab: labels in column A, units or notes in B, periods from column C in the same order everywhere. A formula then reads straight across (`=Revenue!D12*Inputs!$C$8`).
- One block per concept, top to bottom in calculation order; totals under their lines.

## 3. Build with a script, rerun it whole

- `sheet.py` beside this file (in `$TMPDIR` in a chat) writes titles, inputs, tables, totals and the checks tab in the house look and sets up printing: read its first 30 lines and use it for every tab that is a table. A tab by year is plain openpyxl in the same workbook (`b.wb.create_sheet`), and `save()` sets its widths and printing.
- Write one Python script under `.meshpool/build/` in the chat folder (never beside the user's files) and run it with the Python that has openpyxl. To fix something, change the script and run it again; do not patch the saved workbook cell by cell.
- Write formulas as strings (`ws["D12"] = "=D10-D11"`). Typed numbers live only on Inputs and in the historical rows taken from a source; every other cell is a formula.
- No typed number inside a formula (`=D10*1.05` is wrong; the 5% is an input). No hard-coded totals.
- Functions that calculate everywhere: SUM, SUMPRODUCT, SUMIFS, INDEX/MATCH, IF, IFERROR, MIN, MAX, ROUND, NPV, XNPV, EOMONTH, YEARFRAC.
- A newer function (XLOOKUP, LET, FILTER, SORT, UNIQUE, TEXTJOIN and the like): use it when this computer calculates it and the person's Excel is new enough. To see the first, put it in one cell and run `recalc_and_read`: "Not calculated here" means its figure can't be checked on this computer. For the second: TEXTJOIN, IFS, SWITCH, MAXIFS and MINIFS need Excel 2019, XLOOKUP, LET, FILTER, SORT, UNIQUE and SEQUENCE 2021, LAMBDA, TAKE and VSTACK 2024 (Microsoft 365 has them all). For a file meant for older Excel, or when you don't know, use the older ones above. One that already stands in the person's file stays, calculated here or not.
- From a script, write a newer function as the file stores it: `_xlfn.XLOOKUP(`, `_xlfn._xlws.FILTER(`, `_xlfn._xlws.SORT(`, and `_xlpm.` before each name inside LET and LAMBDA (`=_xlfn.LET(_xlpm.x,B2,_xlpm.x*2)`). A result that spills over several cells needs an array reference over all of them: `ws["E2"] = ArrayFormula("E2:E9", "=_xlfn._xlws.SORT(A2:A9)")` (`openpyxl.worksheet.formula`). It keeps that size when the data grows.
- No What-If data tables: LibreOffice can't calculate them and openpyxl can't make them.
- Sensitivity grids are ordinary formulas: each cell recomputes the answer from the row of cash flows with its own rate and growth (SUMPRODUCT over discount factors), never a data table.
- No circular references. Where interest would depend on cash, take interest on the opening balance and say so.
- Signs: costs negative or positive consistently on a tab, stated in column B; subtotals add with SUM, never with a mix of + and -.

## 4. House look

- White background, a pale tint behind header rows only. No banding, no shadows.
- Titles in black, bold for tab titles, headers and totals; never grey text. A list is a table with one row for each thing, never lines with a dash.
- Inputs in blue font, formulas in black, links to other tabs in green.
- Thin lines only: a bottom border under header rows and a top border over totals.
- Number formats: `#,##0;(#,##0);"-"` for money, `0.0%` for rates, `0.00x` for multiples, dates as `d mmm yyyy`. An input is shown with every place it was typed with (5.75%, not 5.8%). Units in the row label or column B (EGP m, USD k).
- Freeze panes under the headers and right of the labels. Column widths fit the labels.
- Sentence case for every label and title, results too: a formula says "passes" or "fails", "ok" or "check", not PASS, FAIL or TRUE. No em dashes.
- A unit stands once: in the number format, the label or its own column.
- Conditional formatting only where it carries a signal: check flags (0 green, not 0 red), sensitivity grids.

## 5. Checks tab

- One row per check with both sides, the difference and a word, ok or check (`checks()` in `sheet.py`): balance sheet balances, totals equal the printed totals, cash ties to the balance sheet, sources and uses tie, no error cells (`=SUMPRODUCT(--ISERROR(range))`).
- One master result at the top that is ok only when all are, shown on the Cover.

## 6. Verify, then deliver

- `recalc_and_read` on the file: fix every error cell and broken formula it lists, rerun the script, recalculate again until clean.
- `excel_audit`: repair every fault as it says, then run it once more. A question you can answer from the request or the sources: put the answer in the file as a note. One you can't: ask it in the reply. Of the looks it lists, move a number typed inside a formula to an input cell. `check_workbook` for the final read of the outputs.
- Read the key outputs back and judge them: signs, orders of magnitude, growth and margins against history. Fix what is not sensible.
- A PDF or summary only when asked, with `make_pdf` from the recalculated numbers.
- Reply with the file name, the three or four numbers that matter, the assumptions the user should check, what is still open or was not checked, and anything you could not source.
