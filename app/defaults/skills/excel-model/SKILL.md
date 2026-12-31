---
name: excel-model
description: Build any Excel workbook or financial model yourself (budget, forecast, three-statement model, comps, LBO, debt, weekly cash, subscriptions, property, fund returns, pricing, tracker, reconciliation) with live formulas, one inputs tab, a checks tab and a clean recalculation. The house standard every workbook follows, DCFs included.
---

# Excel model

You are the Excel engine. You build the workbook yourself, with a Python script and openpyxl, and you do not finish until it recalculates clean. A workbook the user attached or named is changed under skill `excel-model-edit` instead (map it first, edit a copy). For a DCF, follow skill `dcf-model` as well as this one. Unsure which tool fits? `office_find`.

## The method follows from the question

Not from a favourite template. Say what is asked in one line, then take the row that answers it; a job can need two of them.

| The question | What the workbook has to hold | A check that can fail |
| --- | --- | --- |
| What will we earn or spend (budget, forecast) | drivers (price, volume, heads) by period, actuals beside plan | last year from the same formulas against the books |
| Three statements | profit, balance sheet, cash flow, one balance for each account | the balance sheet balances with no plug; cash ties |
| What is it worth (DCF, sum of the parts) | cash flows and a rate that fit each other, each part by its own method, net debt once | value against peers; the parts against the group's own totals |
| What do others trade or sell at (peers, past deals) | one definition and one date for all, middle and range, outliers named | each multiple against its filing |
| Can a buyer pay this (buyout, merger) | sources and uses, debt by layer, exit or shares issued, returns or profit per share | sources equal uses; debt closes at what is left |
| Can they pay it back (credit, debt schedule) | each loan opening, drawn, repaid, closing, interest, cover, headroom to each limit | closing against the bank's letter |
| Do we run out of money (weekly cash) | receipts and payments in the week they fall, one due on a weekend or holiday moved to a day when banks are open (name the weeks it changes), the lowest week, the line of credit | opening against the bank statement |
| Does a customer pay (unit economics, subscriptions, pricing) | customers opening, joined, left, closing; margin after all it takes to serve; months to earn back | customers times price against billed sales |
| Is the building or project worth it (property, projects) | units, area, build cost by month, sales or rent, loan, tax | cost against the quote; cash never below what is lent |
| What did investors get (fund returns) | dated calls and payouts, value left, fees, the split between partners | payouts of all partners add up to the fund's |
| Where do we stand (tracker), what doesn't tie (reconciliation) | one row for each item with owner and date; both lists, matched and open | open items explain the whole difference |

- The method asked for can be wrong for the case: a DCF for a bank, a multiple of a year with a one-off, an average where the lowest week decides. Say so in one sentence, offer the right one, and ask or do both when it changes the answer.
- What can't be done properly with what is there is said in one sentence. A figure that only looks right is worse than none.

## 1. Facts before formulas

- Read every file the user named (`read_document`; `read_financials` for scanned or Arabic PDFs).
- A listed company's history: `fetch_financials` (the audited statements, every printed line with its source page). Market data, guidance and targets: `research_pack`. The web only for what is still missing.
- A row of the user's table bears on the sum by every one of its columns: what they already own, give away, throw out or have on order is not something to buy. Leave it out of the total, or cost only what it does cost (moving it), and say which rows were priced.
- Ask one question only if a number that drives the whole model is missing; otherwise state the assumption on the Inputs tab.
- Every number typed into the workbook has a source, a date and a place (file, page or cell, the words quoted; for the web the address and the day you read it), or is called an assumption with its reason: `b.source(...)` and `b.assumption(why)` in `sheet.py`, which writes the Sources tab and its links. Write a source down when you read it, not at the end, and quote only what stands there. A cell of their workbook is named by its own row number (openpyxl's `cell.coordinate`): a view that leaves out empty rows counts differently. Words out of a document that start with "=" go in as `b.words(...)`.
- Two sources disagree: show both, say which one counts and why (`other=`). A price, rate or other figure that ages carries its date; say when it is old for this decision.

## 2. Plan the tabs before writing

- Keep it compact: the answer first, on a tab that prints on one page (a sentence that says it, the few results that matter, the word of the checks, currency, units and date), and the working behind it in as few tabs as the job needs, with nothing left out.
- Most models are Answer, Inputs, Model, Checks (`s.sources()` puts the sources there too) and the tab Cases that `excel_cases` adds. The blocks of a calculation stand under each other on one tab, each with its `title=`; a tab of its own is for what is read on its own, such as a long list.
- Same column for the same period on every tab: `b.periods([...], units=True)` once, with a column for the unit before them, then `s.lines(...)`. A `s.table(...)` with the periods as headings stands under the same columns. A formula then reads straight across (`=Revenue!D12*Inputs!$C$8`).
- What one period closes with, the next opens with: every balance (loan, cash, stock, customers, fixed assets) is a `s.roll(...)`, and no opening after the first is typed.
- One block per concept, top to bottom in calculation order; totals under their lines.

## 3. Build with a script, rerun it whole

- `sheet.py` beside this file (in `$TMPDIR` in a chat) writes titles, inputs, tables, totals and the checks tab in the house look and sets up printing: read its first 30 lines and use it for every tab that is a table or a model by period. A tab with a layout of its own is plain openpyxl in the same workbook (`b.wb.create_sheet`), and `save()` sets its widths and printing. `save()` also names inputs without a source, figures that the cell named in their source doesn't hold, inputs that no formula reads, and checks that can't fail: put each right, or tell the person.
- Write one Python script under `.meshpool/build/` in the chat folder (never beside the user's files) and run it with the Python that has openpyxl. To fix something, change the script and run it again; do not patch the saved workbook cell by cell.
- Write formulas as strings (`ws["D12"] = "=D10-D11"`). Typed numbers live only on Inputs and in the historical rows taken from a source; every other cell is a formula.
- No typed number inside a formula (`=D10*1.05` is wrong; the 5% is an input). No hard-coded totals.
- Functions that calculate everywhere: SUM, SUMPRODUCT, SUMIFS, INDEX/MATCH, IF, IFERROR, MIN, MAX, ROUND, NPV, XNPV, EOMONTH, YEARFRAC.
- A newer function (XLOOKUP, LET, FILTER, SORT, UNIQUE, TEXTJOIN and the like): use it when this computer calculates it and the person's Excel is new enough. To see the first, put it in one cell and run `recalc_and_read`: "Not calculated here" means its figure can't be checked on this computer. For the second: TEXTJOIN, IFS, SWITCH, MAXIFS and MINIFS need Excel 2019, XLOOKUP, LET, FILTER, SORT, UNIQUE and SEQUENCE 2021, LAMBDA, TAKE and VSTACK 2024 (Microsoft 365 has them all). For a file meant for older Excel, or when you don't know, use the older ones above. One that already stands in the person's file stays, calculated here or not.
- From a script, write a newer function as the file stores it: `_xlfn.XLOOKUP(`, `_xlfn._xlws.FILTER(`, `_xlfn._xlws.SORT(`, and `_xlpm.` before each name inside LET and LAMBDA (`=_xlfn.LET(_xlpm.x,B2,_xlpm.x*2)`). A result that spills over several cells needs an array reference over all of them: `ws["E2"] = ArrayFormula("E2:E9", "=_xlfn._xlws.SORT(A2:A9)")` (`openpyxl.worksheet.formula`). It keeps that size when the data grows.
- No What-If data tables: LibreOffice can't calculate them and openpyxl can't make them.
- A table of outcomes over two inputs is `s.grid(...)`: its middle is today's value of both, a step more and less beside it, so it moves with them. Its formula works the answer out anew from the row of cash flows with `[Rate]` and `[Growth]` of the cell (SUMPRODUCT over discount factors), never a data table.
- No circular references. Where interest would depend on cash, take interest on the opening balance and say so.
- Signs: costs negative or positive consistently on a tab, stated in column B; subtotals add with SUM, never with a mix of + and -.

## 4. House look

- White background, a pale tint behind header rows only. No banding, no shadows.
- Titles in black, bold for tab titles, headers and totals; never grey text. A list is a table with one row for each thing, never lines with a dash.
- Inputs in blue font, formulas in black, links to other tabs in green.
- Thin lines only: a bottom border under header rows and a top border over totals.
- Number formats: `#,##0;(#,##0);"-"` for money, `0.0%` for rates, `0.00x` for multiples, dates as `d mmm yyyy`. An input is shown with every place it was typed with (5.75%, not 5.8%). Units in the row label or column B (EGP m, USD k).
- Freeze panes under the headers and right of the labels. Column widths fit the labels.
- Sentence case for every label and title, results too: a formula says "passes" or "fails", "ok" or "check", not PASS, FAIL or TRUE. No em dashes. A failed check is red by itself; for words of your own name the bad one: `s.table(..., bad="breach")`.
- A unit stands once: in the number format, the label or its own column.
- Conditional formatting only where it carries a signal: check flags (0 green, not 0 red), sensitivity grids.

## 5. Checks tab

- One row per check with both sides, the difference and a word, ok or check (`checks()` in `sheet.py`): balance sheet balances, totals equal the printed totals, cash ties to the balance sheet, sources and uses tie, no error cells (`=SUMPRODUCT(--ISERROR(range))`).
- A check compares two figures that were worked out in different ways, or one with a printed or ledger figure. The same cell on both sides says ok whatever happens.
- One master result at the top that is ok only when all are, shown on the first tab.

## 6. Verify, then deliver

- `recalc_and_read` on the file: fix every error cell and broken formula it lists, rerun the script, recalculate again until clean.
- `excel_audit`: repair every fault as it says, then run it once more. A question you can answer from the request or the sources: put the answer in the file as a note. One you can't: ask it in the reply. Of the looks it lists, move a number typed inside a formula to an input cell. `check_workbook` for the final read of the outputs.
- `excel_cases` for each main result: a low and a high case with the reason for every value, what it depends on most, and what one input has to be for the answer to turn (`limit`: a price, a cover of 1.0x, nothing). All results stand on the one sheet Cases: for the second result run it on the copy that the first run made. Run it again after a change: only the part of that result is replaced. No reason for a low or high value: look for one in the files, or ask.
- Read the key outputs back and judge them: signs, orders of magnitude, growth and margins against history. Fix what is not sensible.
- A PDF or summary only when asked, with `make_pdf` from the recalculated numbers.
- Reply with the file name, the three or four numbers that matter, each with its low and high case and what it hangs on, the assumptions the user should check, what is still open or was not checked, and anything you could not source.
