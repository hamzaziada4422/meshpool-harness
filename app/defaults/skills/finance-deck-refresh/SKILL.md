---
name: finance-deck-refresh
description: Bring a deck the person already has up to date with new figures (last month's board pack, last quarter's results), or check a finished deck before it goes out. Use for "same as last time with the new numbers", roll-forwards, deck checks and "is this ready to send".
---

# Their own deck: new figures, or a last check

## Bring it up to date

Copy their file and change the copy. Never rebuild it: order, layout, fonts, colours and wording are theirs.

1. List every figure on every slide: text, tables, chart data, axis titles, footnotes, sources, notes. The same figure comes in many forms: 485, 485.0, $0.49bn, "nearly half a billion".
2. For each one: the new value and its cell in the new file, or "stays" with the reason (last year, budget).
3. Worked-out figures move too: growth, shares, margins, totals, "up for the third month". Work them out again.
4. Change the value and keep the look: the run in the text, the cell in the table, **the data behind the chart**, not only its label.
5. Read each title against its new figures. "Margin recovers" may be wrong now: rewrite the title in the same style, and the sentence that explains it.
6. Dates, period names, page references and file name. Look for the old month in the whole file: nothing may be left by accident.
7. Look at every page next to the old one. A longer number must still fit.

With python-pptx: change `run.text`, never `text_frame.text`, which drops the look; charts with `chart.replace_data`, and keep the number format.

In your reply: what is different this time and what it means, the titles you changed, what you had no new figure for.

## Check it before it goes out

Change nothing unless asked. Look at the pages and read the text. In this order:

- **One figure, one value** on every slide, in the model and in the memo. Totals add up, percentages match their ends, growth matches the two years.
- **The words match the picture**: the chart goes where the title says, "largest" is the largest, the bridge adds up.
- Units, currency, period and source on each exhibit; one way to write millions and dates.
- The case: does the first page say what to decide, is the worst case there, does any page repeat another or prove nothing?
- Then wording and look: cut off, overlapping, too small, not aligned.

Report by weight: what must be fixed before sending (slide, what it says, what it should say, where that comes from), what should be, what could be. If there is no wrong figure, say so and what you compared it with.
