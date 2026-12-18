# Spacing

Where the space on a Forge content slide goes, as numbers. The tokens live in `app/engines/forge/spacing.py`. The
renderer reads them, and `spacing.audit(deck.pptx)` measures a built deck against them. Measurements are in inches on
a 13.33 x 7.5 in slide. The rules come from the reference decks (see [reference-measurements.md](reference-measurements.md))
and from reviews of Forge's own output.

## The page

| Zone | Rule | Token or constant |
|---|---|---|
| Margins | 0.6 in left, 0.6 in right (the body runs from 0.6 to 12.73 in) | `render.LEFT`, `render.RIGHT` |
| Grid | 24 columns, 0.125 in gutters; every block starts and ends on a column edge | `render.COLS`, `render.GUT` (P7) |
| Title | Bottom-anchored in one box on every content slide: top 0.20 in, last baseline 1.06 in. A one-line and a two-line title share the baseline, and a slide without a subtitle keeps the same position. The section number sits on the same baseline, top right | `SP.TITLE_TOP`, `SP.TITLE_FOOT` (S7) |
| Subtitle | One line under the title, 1.06 to 1.39 in: the measure and unit ("**Gross margin**, % of revenue, Q2 to Q3") | `render.SUB_Y` |
| Title rule | 1.42 in, full width | `render.TITLE_RULE_Y` |
| Body | 1.55 in to the footnotes (6.62 in, or higher when there are several) | `render.BODY_Y`, `render.BODY_B` |
| Footer | Footnotes, rule at 7.02 in, source line, page number | `render.FOOT_RULE_Y`, `render.SRC_Y` |

When the subtitle only repeats the heading of the exhibit under it, the subtitle stays and the heading goes. The
measure belongs in the title zone, where every slide keeps it.

## Rhythm

Blocks in a column stack from the top at fixed gaps:

| Gap | Inches | Use |
|---|---|---|
| Tight | 0.12 | a heading or label to the block it introduces |
| Block | 0.30 | one block to the next in a column; card to card |
| Points | 0.50 | the most the gaps between the cards of one list may open to when the column has room; the gaps stay equal |
| Maximum | 0.75 | the widest gap a column may keep; wider and the block under it reads as loose |

A box is as tall as its text plus at most 0.20 in (`SP.CARD_AIR`). Spare height in a column goes under the column, not
into the boxes or between them. Two short points beside a tall chart are two compact cards at the top, level with the
chart, not two 1.9 in boxes with a line floating in each. A stack that ends well above its neighbour is drawn as open
rows between hairlines, because boxes that stop short read as unfinished.

A chart drawn shorter than its region sits in the middle of the region when nothing heads it, with its annotations.
Bars keep a set thickness, so the region is never taller than the frame the bars are drawn in.

## Type

| Rule | Value |
|---|---|
| Parallel parts (the columns of a summary, the cards of a list, the tiles of a stats row) | one size set for all of them, the largest at which every one fits; never one column shrunk alone |
| Running text on one page | within 4 pt of each other (`SP.TYPE_SPREAD`) |
| Commentary beside an exhibit (a callout, side cards) | the argument sizes: lead 13-14 pt, text 12 pt, plus the density step; never larger than the line that introduces it, never grown past them |
| Executive summary support text | 13-14 pt, and no larger than keeps 26 characters a line in its column |
| Display figures | 24 pt and up; footnotes and source 9 pt |

## Measure

Running text sets at least 26 characters a line (`SP.MEASURE_MIN`). The narrowest column for 14 pt text is
`SP.text_w(14)`, about 2.9 in. A narrower column steps the text down a size, or the layout gives it more width.

## Specific layouts

- **Summary chevrons** are as tall as their claims need (at least 1.0 in, with 0.24 in of air above and below the
  claim), not 40% of the body. The support columns under them share one size. When the row leaves room, the summary's
  key figures sit in a strip at the foot.
- **Side columns** start level with the exhibit beside them.
- **Panels side by side** share their top edge. A miss of 0.06 to 0.45 in reads as a mistake. A larger step, such as
  a heading tab over one panel, is deliberate.

## The audit

`spacing.audit(path, archetypes)` returns one finding per breach for each slide. It reads geometry only (no model,
no render). Covers, dividers, the agenda and the end slide are exempt.

| Code | Rule |
|---|---|
| S1 fill | at most 15% of the body is empty under the lowest block |
| S2 rhythm | no gap in a column wider than 0.75 in, measured for a row from the longest column above it |
| S3 measure | running text sets at least 26 characters a line |
| S4 balance | framed blocks side by side (panels, charts, tables) end within 22% of the body of each other; ragged text is not a breach |
| S5 type | parallel parts share one size; running text keeps within 4 pt |
| S6 align | panels side by side share their top edge |
| S7 title | every content slide's title sits in the deck's title box |

The validator's P20 rules (dead space, thin slide, unaligned feet) still gate a deck. The spacing audit is the finer
measure used to compare one build with the last.
