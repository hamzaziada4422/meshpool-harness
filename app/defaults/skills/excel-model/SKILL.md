---
name: excel-model
description: Build any Excel workbook or financial model yourself (budget, forecast, three-statement model, comps, LBO, pricing, unit economics) with live formulas, one inputs tab, a checks tab and a clean recalculation. The house standard every workbook follows, DCFs included.
---

# Excel model

You are the Excel engine. You build the workbook yourself, with a Python script and openpyxl, and you do not finish until it recalculates clean. A workbook the user attached or named is changed under skill `excel-model-edit` instead (map it first, edit a copy). For a DCF, follow skill `dcf-model` as well as this one. Unsure which tool fits? `office_find`.

## 1. Facts before formulas

- Read every file the user named (`read_document`; `read_financials` for scanned or Arabic PDFs).
- A listed company's history: `fetch_financials` (the audited statements, every printed line with its source page). Market data, guidance and targets: `research_pack`. The web only for what is still missing.
- A row of the user's table bears on the sum by every one of its columns: what they already own, give away, throw out or have on order is not something to buy. Leave it out of the total, or cost only what it does cost (moving it), and say which rows were priced.
- Ask one question only if a number that drives the whole model is missing; otherwise state the assumption on the Inputs tab.
- Every number typed into the workbook has a source and a date on the Sources tab, or is labelled as an assumption.

## 2. Plan the tabs before writing

- Summary first (step 5 below), then Cover (what it is, currency and units, date), Inputs, the calculation tabs, Checks, Sources.
- Same column for the same period on every tab: labels in column A, units or notes in B, periods from column C in the same order everywhere. A formula then reads straight across (`=Revenue!D12*Inputs!$C$8`).
- One block per concept, top to bottom in calculation order; totals under their lines.

## 3. Build with a script, rerun it whole

- Write one Python script under `.meshpool/build/` in the chat folder (never beside the user's files) and run it with the Python that has openpyxl. To fix something, change the script and run it again; do not patch the saved workbook cell by cell.
- Write formulas as strings (`ws["D12"] = "=D10-D11"`). Typed numbers live only on Inputs and in the historical rows taken from a source; every other cell is a formula.
- No typed number inside a formula (`=D10*1.05` is wrong; the 5% is an input). No hard-coded totals.
- Functions that recalculate everywhere: SUM, SUMPRODUCT, INDEX/MATCH, IF, IFERROR, MIN, MAX, ROUND, NPV, XNPV, EOMONTH, YEARFRAC. Not XLOOKUP, LET, LAMBDA, FILTER, dynamic arrays or What-If data tables: they break in LibreOffice and older Excel.
- Sensitivity grids are ordinary formulas: each cell recomputes the answer from the row of cash flows with its own rate and growth (SUMPRODUCT over discount factors), never a data table.
- A list that will grow (corrections, invoices, loans) is read whole by every formula that uses it, with its empty rows (`=SUM(Inputs!D9:D12)`), never by the one row that is filled today.
- No circular references. Where interest would depend on cash, take interest on the opening balance and say so.
- Signs: costs negative or positive consistently on a tab, stated in column B; subtotals add with SUM, never with a mix of + and -.

## 4. House look

- White background. No grey fills, no banding, no shadows.
- Titles and headers in black (bold for tab titles and totals); never grey text.
- Inputs in blue font, formulas in black, links to other tabs in green.
- Thin lines only: a bottom border under header rows and a top border over totals.
- Number formats: `#,##0;(#,##0);"-"` for money, `0.0%` for rates, `0.00x` for multiples, dates as `d mmm yyyy`. Units in the row label or column B (EGP m, USD k).
- Freeze panes under the headers and right of the labels. Column widths fit the labels.
- Sentence case for every label and title. No em dashes.
- Conditional formatting only where it carries a signal: check flags (0 green, not 0 red), sensitivity grids.

## 5. The first tab carries the decision

When every other tab is written, add it with `edit_office_file`, `in_place`, one step: `{"op": "add_summary", "summary": {...}}`. It writes one printed page in front of the others and links every figure to the cell that works it out.

```json
{"title": "Lend EUR 40.0 million: cover holds in three cases of four",
 "about": "Harbour Row, EUR million, model of 3 March 2026",
 "decisions": [{"question": "Do we lend?", "answer": "Yes, EUR 40.0 million at 4.25% over Euribor", "why": "Cover stays above 1.20x unless rents fall 30%"}],
 "outputs": [{"label": "Lowest interest cover", "cell": "Cases!C9", "limit": "Inputs!C7", "test": ">=", "note": "Year 2, rents fall 15%"}],
 "cases": {"columns": ["Base", "Rents fall 30%"], "rows": [{"label": "Interest cover", "cells": ["Cases!B9", "Cases!C9"], "limit": "Inputs!C7", "test": ">="}]},
 "charts": [{"title": "Cash falls under its floor in week 8", "kind": "line", "categories": "Cash!B3:M3", "series": [{"name": "Cash", "values": "Cash!B9:M9"}], "limit": "Inputs!C8", "limit_name": "Floor"}],
 "side": [{"head": "Conditions", "lines": ["Cash is swept below 1.35x cover"]}]}
```

- The title says what to do and why. The answers are the ones in the memo and the slides, word for word.
- Outputs: the four to six figures the decision turns on, each against its limit where there is one. `test` is the side of the limit that is right.
- Cases side by side, the base first and the worst one always there.
- Two to four charts, each titled with what it shows. One figure is not a chart.
- Figures in the sentences are cells, so they follow the model: write `{{Model!C4}}`, or the figure as one cell shows it. One that no cell shows is sent back.
- `"case"` says which case the answer is written for (else the first of the cases); `"lang"` is the language of the page in two letters ("fr"). A red line comes up by itself when a limit no longer says what it said.
- The reply lists inputs that are not in blue or have no source beside them: put those right in the script, run it again and add the tab again.
- Look at the printed page before you deliver it.

## 6. Checks tab

- One row per check, each a formula that is 0 when right: balance sheet balances, totals equal the printed totals, cash ties to the balance sheet, sources and uses tie, no error cells (`=SUMPRODUCT(--ISERROR(range))`).
- A master check at the top: the sum of the absolute values of all checks, shown on the Summary.

## 7. Verify, then deliver

- `recalc_and_read` on the file: fix every error cell and broken formula it lists, rerun the script, recalculate again until clean.
- `excel_audit`: no hard-coded numbers in calculation rows, no broken rows, no errors. `check_workbook` for the final read of the outputs.
- Read the key outputs back and judge them: signs, orders of magnitude, growth and margins against history. Fix what is not sensible.
- A PDF or summary only when asked, with `make_pdf` from the recalculated numbers.
- Reply with the file name, the three or four numbers that matter, the assumptions the user should check, and anything you could not source.
