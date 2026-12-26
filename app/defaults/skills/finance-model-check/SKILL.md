---
name: finance-model-check
description: Find the mistakes in somebody's spreadsheet or financial model, say how much each one matters in money, and fix them in a copy when asked. Use for model review, audit, "check my formulas", "it doesn't balance", or checking a memo against its model.
---

# Checking a model

Asked to find mistakes, change nothing: the file stays as it is. Asked to fix them, work in a copy.

## 1. Read it as formulas and as values

Load it twice with openpyxl, `data_only=False` and `True`. List each sheet, hidden sheets, rows and columns too, and the named ranges. Follow the main result back to its inputs, cell by cell, before you judge anything.

## 2. Look for these

**Formulas**: one cell in a row built differently from its neighbours; a typed number where the row has formulas; a number typed inside a formula; a SUM that misses the first or last row; a link to the wrong year, sheet or case; error cells; thousands added to millions; percent stored as whole numbers.

**Logic of any model**: signs of costs and of working capital; the balance sheet balances in each year and cash ties; opening equals last closing; tax on the right profit; growth and margins against the company's own past.

**DCF**: interest inside free cash flow; a year discounted one period too many or few; the terminal value not discounted, or on a cash flow whose capex is below depreciation for ever; growth near or over the discount rate; WACC on book weights or debt before tax; net debt of another date; shares without options.
**Buyout**: fees missing from uses; exit multiple on the wrong year's EBITDA; sweep paying more than the balance; interest added to the loan missing; management's share left out of the return.
**Merger**: shares before the deal in the new EPS; synergies in full from year one; lost interest on cash, new interest or amortisation missing; tax left off one of them.
**Lending**: cover without principal; loan to value on an old value; covenant on another definition than the contract.

## 3. Measure each one

Repair each mistake alone in a scratch copy, recalculate, and note what the main result does. Then repair all together: the total is not the sum. A finding without its effect is half a finding. If something is odd but may be meant, call it a question, not a mistake.

## 4. Report

As long as they asked. First line: whether the result can be used, what it is now and what it is when repaired. Then a table, the costliest first: cell | what is wrong | what it should be | effect on the result. Add what you checked and found right, in one line.

When fixing: only the cells named, in the model's own style, each marked with a note, and a tab "Changes" with cell, old formula, new formula, result before and after. Write a formula there as text, with a word before the "=" ("was =C4*1.06"), and end that tab with `finish(sheet)` from `sheet.py`, so it reads and prints. Then give the repaired result in the base case and in the downside.
