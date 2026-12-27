---
name: finance-work
description: How any finance file is thought through before a cell or page is made (the answer, the reasons with figures, the case against, what would change it), and which one guide fits the job. Use for any credit, deal, valuation, reporting, close or model question that ends in a paper, a workbook or slides.
---

# Finance work

## The guide for the job

This page is half of it. Read the one that fits now, in your next command, before the files are planned: `cat "$TMPDIR/<name>.md"`, or the skill of that name. It holds the steps, the traps and the pages of that job.
- finance-credit-paper: lend or not, how much, covenants, spreading accounts
- finance-lbo: a buyout, returns, an investment committee paper
- finance-buy-side-deal-analysis: a company buys another, merger model, accretion, exchange ratio
- finance-variance-analysis: budget against actual, monthly report, board pack, forecast for the year
- finance-reconciliation: an account that doesn't tie, month-end journals
- finance-model-check: find or fix the mistakes in a model
- finance-trading-comps: peers and multiples
- finance-results-note: a listed company's results, estimates and rating
- finance-teaser: a blind profile and the buyer list
- finance-deck-refresh: bring their own deck up to date, or check it before it goes out

## Settle this first

Write it for yourself in a few lines, with figures you worked out from their files, before any page:

1. **The answer.** One sentence: what to do, at what price, amount or terms. If the figures don't carry a yes, say no, or yes on terms.
2. **Two or three reasons**, each with the one figure that proves it.
3. **The strongest case against**, with its figure, as the person who disagrees would put it, and why the answer still stands or which term covers it.
4. **What would change the answer**: the one input that matters most and the level at which the answer turns. Solve for that level in the model.

A line without a figure means the work is not done yet. Then write the page titles as a list and read them alone: they must tell the whole case, answer first.
- Not a title: "Leverage analysis". A title: "Leverage peaks at 4.1x in 2027, inside the 4.5x limit only if the lease is renewed".

## Then make the files

- Read every attachment to the end first. Length, format, template, policy limits and definitions often stand in a term sheet or an email, not in the message. The newest instruction wins.
- Figures from a photo or a scan need two readings: your own, and the text marked OCR in the message or from `read_document`; without either, a second look at an enlarged cut. Compare every figure and add up every printed total. Two read figures added go in as a formula, `=5120+430`. A figure worked out as the remainder of a total swallows every misreading beside it: first look at each of those lines again, enlarged. A part larger than its whole, or a note that doesn't fit its line, was misread. A figure that no total proves, such as one in a note or beside a blurred line, is marked in the file and in your reply as read from a picture, to be confirmed.
- Model first. Every figure on a page, in a memo and in your reply is read by code from the recalculated workbook, never typed again: one figure, one value, one rounding, one date, one case.
- A new workbook gets its look from `sheet.py`, which lies in `$TMPDIR` in a chat: `import os, sys; sys.path.insert(0, os.environ["TMPDIR"]); from sheet import Book, finish`. Write tables with `Book` (its first 30 lines say how), or write plain openpyxl and call `finish(wb)` just before `wb.save()`: widths, gaps between a value and its source, print set-up. In a file they gave, only a sheet you added: `finish(sheet)`.
- What a seller, sponsor or manager says is a claim. Test it against the rows. If their figure differs from yours, show the step between the two: other top, other bottom, or other date.
- Beside a recommendation stand the downside you modelled and what it does to the money.
- Mark each assumption of yours as one, on the page and in the workbook. Tests read "passes" or "fails", not in capitals.
- On a slide the title carries the message. No box across the bottom that says it again.
- Thousands or millions, currency, month or year to date, last twelve months or next: check before you add or divide, and write the unit on every table and chart.
- Your reply: the answer with its figure, the one weak point, what they must decide. Not how you worked.
