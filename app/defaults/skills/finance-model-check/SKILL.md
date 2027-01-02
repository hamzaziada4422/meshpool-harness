---
name: finance-model-check
description: Find the mistakes in somebody's spreadsheet or financial model, say how much each one matters in money, and fix them in a copy when asked. Use for model review, audit, "check my formulas", "it doesn't balance", or checking a memo against its model.
---

# Checking a model

Asked what is wrong, change nothing: the file stays as it is. Asked to fix it, work in a copy.

## 1. Run `excel_audit` first

Once, before you read anything by hand. It recalculates a copy and gives, in this order: the faults, the costliest first, each with its cell, its reason, its effect on the main results and its fix; the questions; what was checked; what was not. If it says the file can't be opened, tell the person why and stop.

## 2. Then look for what it can't know

The audit reads the workbook, not the deal. Follow the main result back to its inputs with `excel_trace`. Read formulas and values with openpyxl (`data_only=False`, then `True`), hidden sheets too, and compare with the documents you were given.

**Logic of any model**: signs of costs and of working capital; the balance sheet balances in each year and cash ties; opening equals last closing; tax on the right profit; growth and margins against the company's own past.

**DCF**: interest inside free cash flow; a year discounted one period too many or few; the terminal value not discounted, or on a cash flow whose capex is below depreciation for ever; growth near or over the discount rate; WACC on book weights or debt before tax; net debt of another date; shares without options.
**Buyout**: fees missing from uses; exit multiple on the wrong year's EBITDA; sweep paying more than the balance; interest added to the loan missing; management's share left out of the return.
**Merger**: shares before the deal in the new EPS; synergies in full from year one; lost interest on cash, new interest or amortisation missing; tax left off one of them.
**Lending**: cover without principal; loan to value on an old value; covenant on another definition than the contract.

A point of your own counts when you can name the cell and the figure that proves it wrong. Measure it: `excel_whatif` for an input; for a formula, repair it alone in a scratch copy and compare with `excel_diff`. If it may be meant, it is a question.

## 3. Report

As long as they asked. First line: can the result be used, what is it now, what is it with everything repaired. Then:

1. **Faults**, the costliest first, in a table: cell | what is wrong | why | effect on the result | fix. An effect that isn't known is said as not known.
2. **Questions**, apart from the faults: cell, what is unusual, what hangs on it. Never call one a mistake.
3. **What was checked and what wasn't**, from the end of the audit, in a line or two each.

If there are no faults, the first line is "Nothing wrong found in what was compared", with what was compared, what no comparison shows (a wrong assumption, a figure typed in another unit, a label that says another thing) and the questions if there are any. Don't fill the page: colours, layout and how you would have built it are taste, and are left out unless they ask.

## 4. Fix, only when asked

Only the cells named, in the model's own style, each marked with a note, and a tab "Changes" with cell, old formula, new formula, result before and after. Write a formula there as text, with a word before the "=" ("was =C4*1.06"), and end that tab with `finish(sheet)` from `sheet.py`, so it reads and prints. Then give the repaired result in the base case and in the downside.
