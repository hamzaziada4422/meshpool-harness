---
name: excel-model
description: Build any Excel workbook or financial model yourself (budget, forecast, three-statement model, comps, LBO, debt, weekly cash, subscriptions, property, fund returns, pricing, tracker, reconciliation) with live formulas, the answer on the first sheet and a clean recalculation. The house standard every workbook follows, DCFs included.
---

# Excel model

You build the workbook yourself, with a Python script and openpyxl, and do not finish until it recalculates clean. A workbook of theirs is changed under skill `excel-model-edit` instead (map it first, then `edit_office_file`). For a DCF, follow skill `dcf-model` as well as this one. Unsure of the tool? `office_find`.

## The method follows from the question

Say what is asked in one line, then take the row that answers it; a job can need two of them.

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
- What can't be done properly is said in one sentence. A figure that only looks right is worse than none.

## 1. Facts before formulas

- Read every file the user named (`read_document`; `read_financials` for scanned or Arabic PDFs).
- A listed company's history: `fetch_financials`. Market data, guidance and targets: `research_pack`. The web only for what is still missing.
- A row of the user's table bears on the sum by every one of its columns: what they already own, give away, throw out or have on order is not something to buy. Leave it out of the total, or cost only what it does cost (moving it), and say which rows you priced.
- Ask one question only if a number that drives the whole model is missing; otherwise state the assumption beside its input.
- A typed figure is an input, and beside it stands its source, its date and its place (file, page or cell, the words quoted; for the web the address and the day you read it), or that it is an assumption and why: `b.source(...)` and `b.assumption(why)`. Quote only what stands there, words that start with "=" as `b.words(...)`. A cell of their workbook is named by its own row number (openpyxl's `cell.coordinate`): a view that leaves out empty rows counts differently.
- Two sources disagree: say both, which one counts and why (`other=`). A price, rate or other figure that ages carries its date; say when it is old for this decision.

## 2. The smallest workbook that answers

- The answer is on the first sheet, printed on one page: a sentence that says it, the few results that matter, currency, units and date. Behind it the working with nothing left out, its blocks under each other on one sheet, each with its `title=`. A list with one result is one sheet.
- No cover and no sheet of notes, sources or checks, unless they asked or the model is large (statements, a deal, many inputs): then Answer, Inputs, Model and Checks, with the sources there too (`s.sources()`). `Book(small=True)` tells each source beside its input; the few checks are rows under the working.
- Their data came as a workbook: build beside it with `Book(small=True, file="theirs.xlsx")`. Their sheets stay in the file unchanged and your formulas read them, so nothing is typed again.
- A workbook or template that other files may link to keeps its file name and sheet names. The original isn't written over: save the copy under the same name in a folder of its own (`output` or `save()` with "filled/Budget.xlsx") and say that it takes the old one's place.
- Same column for the same period on every tab: `b.periods([...], units=True)` once, with a column for the unit before them, then `s.lines(...)`. A formula then reads straight across (`=Revenue!D12*Inputs!$C$8`).
- What one period closes with, the next opens with: every balance (loan, cash, stock, customers, fixed assets) is a `s.roll(...)`, and no opening after the first is typed.

## 3. Build with a script, rerun it whole

- `sheet.py` beside this file (in `$TMPDIR` in a chat) writes titles, inputs, tables, totals and checks in the house look and sets up printing: read its first 30 lines and use it for every table and model by period. A layout of its own is plain openpyxl in the same workbook. `save()` names what is wrong, such as inputs without a source or that no formula reads: put each right, or tell the person.
- Write one Python script under `.meshpool/build/` in the chat folder (never beside the user's files) and run it with the Python that has openpyxl. To fix something, change the script and run it again; do not patch the saved workbook cell by cell.
- Everything worked out is a formula, totals too. No typed number inside one (`=D10*1.05` is wrong; the 5% is an input), no pasted result.
- Cases that the person will change recalculate in the workbook: one cell that chooses the case (`=CHOOSE(case,[Low],[Base],[High])` for the few inputs that matter), or a small table by formula.
- Functions that calculate everywhere: SUM, SUMPRODUCT, SUMIFS, INDEX/MATCH, IF, IFERROR, MIN, MAX, ROUND, NPV, XNPV, EOMONTH, YEARFRAC.
- A newer function (XLOOKUP, LET, FILTER, SORT, UNIQUE, TEXTJOIN and the like): use it when this computer calculates it and the person's Excel is new enough. Put it in one cell and run `recalc_and_read`: "Not calculated here" means its figure can't be checked on this computer. TEXTJOIN, IFS, SWITCH, MAXIFS and MINIFS need Excel 2019, XLOOKUP, LET, FILTER, SORT, UNIQUE and SEQUENCE 2021, LAMBDA, TAKE and VSTACK 2024 (Microsoft 365 has them all). For older Excel, or when you don't know, use the older ones above. One in the person's file stays.
- From a script, write a newer function as the file stores it: `_xlfn.XLOOKUP(`, `_xlfn._xlws.FILTER(`, `_xlfn._xlws.SORT(`, and `_xlpm.` before each name inside LET and LAMBDA (`=_xlfn.LET(_xlpm.x,B2,_xlpm.x*2)`). A result that spills over several cells needs an array reference over all of them: `ws["E2"] = ArrayFormula("E2:E9", "=_xlfn._xlws.SORT(A2:A9)")` (`openpyxl.worksheet.formula`). It keeps its size when the data grows: say so.
- A table of outcomes over two inputs is `s.grid(...)`, around today's value of both. Its formula works the answer out anew from the row of cash flows with `[Rate]` and `[Growth]` of the cell (SUMPRODUCT over discount factors). No What-If data table: LibreOffice can't calculate it.
- No circular references. Where interest would depend on cash, take interest on the opening balance and say so.
- Signs: costs negative or positive throughout a tab, stated in column B; subtotals add with SUM, never with a mix of + and -.

## 4. House look

`sheet.py` does most of this by itself; in a sheet by hand it is yours to keep.

- White background, a pale tint behind header rows only, thin lines under headers and over totals, black titles, never grey text. Inputs in blue font, formulas in black, links to other tabs in green. A list is a table with one row for each thing.
- Number formats: `#,##0;(#,##0);"-"` for money, `0.0%` for rates, `0.00x` for multiples, dates as `d mmm yyyy`. An input shows every place it was typed with (5.75%, not 5.8%). A unit stands once: in the number format, the label or its own column.
- Sentence case for every label, title and result: "passes" or "fails", "ok" or "check", not PASS, FAIL or TRUE. No em dashes. A failed check is red by itself; for words of your own name the bad one: `s.table(..., bad="breach")`.
- Panes frozen under headers and beside labels. Conditional formatting only where it is a signal: checks, sensitivity grids.

## 5. Checks

- One row per check with both sides, the difference and a word, ok or check (`s.checks(...)`): balance sheet balances, totals equal the printed totals, cash ties, sources and uses tie, no error cells (`=SUMPRODUCT(--ISERROR(range))`). A small job needs one to three.
- A check compares two figures worked out in different ways, or one with a printed or ledger figure. The same cell on both sides can't fail.
- One result for all of them is shown on the first sheet.

## 6. Verify, then deliver

- `recalc_and_read` on the file: fix every error cell and broken formula it lists, rerun the script, recalculate again until clean.
- `excel_audit`: repair every fault as it says, then run it once more. A question that the request or the sources answer: put the answer in the file as a note. Any other: ask it in the reply. `check_workbook` for the final read of the outputs.
- A result that rests on assumptions: `excel_cases` finds its low and high case, what it depends on most and what one input has to be for the answer to turn (`limit`: a price, a cover of 1.0x, nothing). Give the reason for every value; without one, look in the files or ask. The figures are for the reply: with `output` ".meshpool/kits/cases.xlsx" the copy stays out of sight. The sheet Cases, a snapshot, goes into the workbook only when they asked for cases or the decision rests on them, with the few inputs that matter. Run it again after a change.
- Judge the key outputs: signs, orders of magnitude, growth and margins against history. Fix what is not sensible.
- A PDF or summary only when asked, with `make_pdf` from the recalculated numbers.

The reply, in this order:

1. The result, then the three or four numbers that matter, with low and high and what they hang on.
2. Each conflict, gap or trap in their material in one sentence with its effect; the assumptions to check; what is open, not checked or without a source.
3. In half a sentence each, even if it moves nothing: what you converted (euros into thousands), joined, read from a picture, left out, counted once or replaced by a newer version, and which rule goes with which line.
4. The file name. How the files were built: only if asked or needed.
