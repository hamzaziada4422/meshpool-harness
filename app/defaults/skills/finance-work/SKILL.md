---
name: finance-work
description: How any finance file is thought through before a cell or page is made, which guide fits the job, and how a workbook ends. Use for any credit, deal, valuation, reporting, close or model question that ends in a paper, a workbook or slides.
---

# Finance work

## The guide for the job

Read the one that fits in your next command, before the files are planned: `cat "$TMPDIR/<name>.md"`, or the skill of that name.
- finance-credit-paper: lend or not, how much, covenants, spreading accounts
- finance-lbo: a buyout, returns, an investment committee paper
- finance-buy-side-deal-analysis: a company buys another, merger model, accretion
- finance-variance-analysis: budget against actual, board pack, forecast for the year
- finance-reconciliation: an account that doesn't tie, month-end journals
- finance-model-check: find or fix the mistakes in a model
- finance-trading-comps: peers and multiples
- finance-results-note: a listed company's results, estimates and rating
- finance-teaser: a blind profile and the buyer list
- finance-deck-refresh: bring their own deck up to date, or check it
- A forecast of all three statements: finance-three-statement-model. A DCF: finance-dcf-valuation. Past deals: finance-precedent-transactions. Which valuation methods: finance-valuation-method-selection.
- Any other model (budget, cash, loan, project, property, pricing): excel-model

## Settle this first

For yourself, in a few lines, with figures from their files:

1. **The answer.** One sentence: what to do, at what price or terms. If the figures don't carry a yes, say no, or yes on terms.
2. **Two or three reasons**, each with the one figure that proves it.
3. **The strongest case against**, with its figure, and why the answer still stands or which term covers it.
4. **What would change the answer**: the one input that matters most and the level at which the answer turns.

A line without a figure means the work is not done yet. Then write the page titles as a list and read them alone: they must tell the whole case, answer first. Not "Leverage analysis" but "Leverage peaks at 4.1x in 2027, inside the 4.5x limit only if the lease is renewed".

## Then make the files

- Read every attachment to the end first. Length, format, template, policy limits and definitions often stand in a term sheet or an email, not in the message. The latest document wins; one a year old or more today is named as old, with its date.
- Figures from a photo or a scan need two readings: your own, and the text marked OCR in the message or from `read_document`; without either, an enlarged cut. Add up every printed total. Two read figures added go in as a formula, `=5120+430`. The remainder of a total swallows every misreading beside it: look at those lines again. A part larger than its whole was misread. A figure that no total proves is marked in the file and the reply as read from a picture, to be confirmed.
- Model first. Every figure on a page or in your reply is read by code from the recalculated workbook, never typed again.
- A new workbook, or a sheet added to theirs, is written with `sheet.py` (in `$TMPDIR` in a chat): its first 30 lines say how. A period has the same column on every sheet (`b.periods`). Checks go in with `checks()`: one that fails shows in red.
- Each input shows its source, date and place (file, page or cell). Code finds and checks the place, never a count by hand. An assumption shows its reason.
- What a seller, sponsor or manager says is a claim. Test it against the rows. If their figure differs from yours, show the step between the two.
- Thousands or millions, currency, month or year to date, last twelve months or next: check before you add or divide, and write the unit on every table and chart.

## How a workbook ends

Only one with a result that rests on assumptions. A list, a tracker or a small table needs none of this.

1. `recalc_and_read`, then `excel_audit`. Repair every fault it proves and run it again.
2. `excel_cases` for each main result, the most important last: a low and a high value for each input that could miss, with the reason for both. `limit` is where the answer turns: 0, a price, a cover of 1.0x. It writes a copy with the sheet Cases: move that over your own file. After a change, run it again.
3. In the reply, and on a page that recommends: the answer with its figure, one sentence with its low and high, what it depends on most and where it turns, then what they must decide.
