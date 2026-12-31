---
name: finance-work
description: How any finance file is thought through, which guide fits the job, how a workbook ends and what the reply says. Use for any credit, deal, valuation, reporting, close or model question.
---

# Finance work

## The guide for the job

Read the one that fits in your next command: `cat "$TMPDIR/<name>.md"`, or the skill of that name.
- finance-credit-paper: lend or not, how much, covenants, spreading accounts
- finance-lbo: a buyout, its returns and committee paper
- finance-buy-side-deal-analysis: a company buys another, merger model, accretion
- finance-variance-analysis: budget against actual, board pack, the year's forecast
- finance-reconciliation: an account that doesn't tie, month-end journals
- finance-model-check: find or fix a model's mistakes
- finance-trading-comps: peers and multiples
- finance-results-note: a listed company's results, estimates and rating
- finance-teaser: a blind profile and the buyer list
- finance-deck-refresh: bring their own deck up to date, or check it
- Three statements: finance-three-statement-model. A DCF: finance-dcf-valuation. Past deals: finance-precedent-transactions. Which methods: finance-valuation-method-selection.
- Any other model (budget, cash, loan, project, property, pricing): excel-model

## Settle this first

For yourself, in a few lines:

1. **The answer.** One sentence: what to do, at what price or terms. Figures that don't carry a yes: no, or yes on terms.
2. **Two or three reasons**, each with the figure that proves it.
3. **The strongest case against**, and why the answer stands or which term covers it.
4. **What would change the answer**: the one input that matters most, and the level where it turns.

No line without a figure. Then list the page titles and read them alone: they tell the whole case, answer first. "Leverage peaks at 4.1x, under the 4.5x limit", not "Leverage analysis".

## Then make the files

- Read every attachment to the end first: length, template, limits and definitions often stand only there. The latest document wins; one a year old or more today is named as old, with date.
- Figures from a photo or a scan need two readings: your own, and the text marked OCR in the message or from `read_document`; else an enlarged cut. Add up every printed total. A remainder swallows the misreadings beside it: look there again. A part larger than its whole was misread. Two read figures added go in as a formula, `=5120+430`. A figure that no total proves is marked in file and reply: read from a picture, to be confirmed.
- Model first. Code reads every figure of a page or reply from the recalculated workbook; none is retyped.
- Write a new workbook or an added sheet with `sheet.py` (in a chat in `$TMPDIR`): read its first 30 lines. A period has the same column on every sheet (`b.periods`). `checks()` shows one that fails in red.
- Each input shows its source, date and place (file, page or cell). Code finds the place, never a count by hand. An assumption shows its reason.
- Test what a seller, sponsor or manager says against the rows, and show the step from their figure to yours.
- Check thousands or millions, currency and period (month, year to date, last or next twelve months) before you add or divide, and write them on every table and chart. Ratios of two companies compare only on one basis: set the amounts beside them.

## How a workbook ends

Only when a result rests on assumptions. A list, a tracker or a small table needs none of this.

1. `recalc_and_read`, then `excel_audit`. Repair each fault it proves, run it again.
2. `excel_cases` for each main result, the most important last: a low and a high value for each input that could miss, with the reason for both. A cost the base already bears is not taken off again. `limit` is where the answer turns: 0, a price, a cover of 1.0x. It writes a copy with the sheet Cases: move that over your file. Run it again after a change.

## The reply

In the reply, and on a page that recommends, in this order, ready to pass on:

1. The answer with its figure, and the terms you recommend: amount, how long, price, conditions.
2. More than three main figures: a small table, with the totals and the net amount, not only parts.
3. One sentence: the low and high, what it depends on most and where it turns. If the file also holds a harsher basis, give that figure too.
4. The open question or assumption that moves the answer most: what the answer becomes the other way, then ask it plainly.
