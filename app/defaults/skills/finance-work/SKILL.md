---
name: finance-work
description: How any finance file is thought through, which guide fits, how a workbook ends and what the reply says. Use for any credit, deal, valuation, reporting, close or model question.
---

# Finance work

## The guide for the job

Read the one that fits next: `cat "$TMPDIR/<name>.md"`, or the skill of that name.
- finance-credit-paper: lend or not, how much, covenants
- finance-lbo: a buyout, its returns and committee paper
- finance-buy-side-deal-analysis: one company buys another
- finance-variance-analysis: budget against actual, board pack, the year's forecast
- finance-reconciliation: an account that doesn't tie, journals
- finance-model-check: find or fix a model's mistakes
- finance-trading-comps: peers and multiples
- finance-results-note: a listed company's results
- finance-teaser: a blind profile and the buyer list
- finance-deck-refresh: update or check their own deck
- Three statements: finance-three-statement-model. A DCF: finance-dcf-valuation. Past deals: finance-precedent-transactions. Which methods: finance-valuation-method-selection.
- Any other model (budget, cash, loan, property): excel-model

## Settle this first

1. **The answer.** One sentence: what to do, at what price or terms. No clear yes: no, or yes on terms.
2. **Two or three reasons**, each with its figure.
3. **The strongest case against**, and why the answer stands or which term covers it.
4. **What would change the answer**: the input that matters most, and where it turns.

No line without a figure. List the page titles and read them alone: they tell the case, answer first. "Leverage peaks at 4.1x, under the 4.5x limit".

## Then make the files

- Read every attachment to the end: template, limits and definitions often stand only there. The latest wins; one a year old or more today is named as old, with date.
- Figures from a photo or a scan need two readings: your own, and the text marked OCR in the message or from `read_document`; else an enlarged cut. Add up every printed total. A remainder swallows the misreadings beside it: look again there, and at a part larger than its whole. Two read figures added go in as `=5120+430`. One that no total proves is marked "from a picture, to be confirmed".
- Model first. Code reads each figure of a page or reply from the workbook.
- The smallest workbook that answers, with `sheet.py` (in a chat in `$TMPDIR`; read its first 30 lines): the result on the first sheet, the working behind it, no sheets of sources, notes or checks unless asked or the model is large. Their sheets stay in it, read by formula. A period has the same column on every sheet (`b.periods`). `checks()` shows a failure in red.
- Beside each input stand its source, date and place (file, page or cell), found by code. An assumption shows its reason.
- Test a seller's or manager's claim against the rows; show the step to yours.
- Check thousands or millions, currency and period (month, year to date, last or next twelve months) before you add or divide and write them on every table and chart. Ratios need one basis, and the amounts beside them.

## How a workbook ends

Only when a result rests on assumptions. A list, a tracker or a small table needs none.

1. `recalc_and_read`, then `excel_audit`; repair each fault, repeat.
2. `excel_cases` for the main results: a low and a high value with a reason for each input that could miss. A cost the base already bears is not taken off again. `limit` is where the answer turns: 0, a price, a cover of 1.0x. It feeds the reply: `output` ".meshpool/kits/cases.xlsx", out of sight. Cases stand in the workbook only if they ask for them or decide by them: a few inputs that matter, a switch or a small table by formula.

## The reply

In the reply, and on a page that recommends:

1. The answer with its figure, and the terms you recommend: amount, how long, price, conditions.
2. More than three main figures: a small table with the totals and the net amount.
3. One sentence: the low and high, what it depends on most and where it turns, and the figure of a harsher basis in the file.
4. Each conflict, gap or trap in their material in one sentence with its effect. The open question that moves the answer most: what it becomes the other way, then ask.

Then, half a sentence each, even if it moves nothing: what you converted, joined, read from a picture, left out, counted once or replaced by a newer version, and which rule goes with which line. Last, how the files were built.
