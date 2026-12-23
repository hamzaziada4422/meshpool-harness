Deck guide (loaded into every deck prompt; 0.0.33)

Pick the visual from the message, then write the words for it. A slide whose message is:
- a ranking or comparison: a bar or column chart, the bar that matters in the accent colour, the rest muted,
  values on the bars.
- a change over time: a line or column chart labelled directly, with the change shown on the chart (an arrow
  or a badge: "+32% since 2023").
- steps in order: a numbered process, each step a 2-4 word name and one short line.
- a loop that returns to its start (a water cycle, a flywheel, a renewal cycle, a feedback loop): a cycle,
  drawn as a circle, one place per stage. Never a straight row of chevrons for something circular.
- a narrowing or a hierarchy: a funnel (fewer at each stage) or a pyramid (foundation at the bottom).
- 2 to 4 parallel ideas (pillars, options, drivers, risks): equal numbered cards side by side.
- a position on two dimensions: a 2x2 matrix with the items placed and the quadrant that matters marked.
- what two or three things share: a Venn.
- a plan: a roadmap whose every milestone says what happens and when.
- detailed figures to compare: a table with the one column or row that matters highlighted and a short
  conclusion under it.
- one result that matters most: a big number with a short label, and at most three supporting numbers.

Use the template library. The engine draws a slide from the user's template library when the slide is one
clean structure: a process, a cycle, a funnel, a pyramid, a timeline, a 2x2, a Venn, an agenda, or 2-4
text blocks side by side. So plan each slide around one of those structures, with a short takeaway and at
most three supporting figures beside it. A slide that piles a chart, a process, tiles and a callout
together cannot be drawn from a template and reads as clutter; two to four charts of the same kind that prove one
point together (an exhibit set) are not clutter.

Fill the page, without crowding it:
- Every content slide carries a real exhibit and enough evidence to stand alone. A slide with one short
  line or two lonely bars is near-empty: add the comparison, the driver or the implication, each with its
  number, or merge the slide into its neighbour.
- Nothing overlaps and nothing is cut: if the words do not fit, say less, never shrink the type below the
  deck's scale.
- No decoration: no lines down the left edge, no bars under titles, no stripes, no shapes that carry no
  information.

Say each thing once. A number appears in one place on a slide and on one slide in the deck (the executive
summary is the only summary). Each slide adds new evidence; a later slide never repeats an earlier one's
point or figures.

Icons by default (0.0.41), drawn as filled badges. Every step, stage, card, pillar, option and summary point
gets an "icon": one concrete noun for what it is about (coins, factory, truck, shield, users, target), never the
same icon twice on a slide, and none on charts, tables, titles, source lines, quotes or the cover. When the user
asks for no icons, give none: the layouts number their units instead.

Two to four exhibits on one slide (an exhibit set). When the title's claim rests on two to four measures that
move together (revenue and margin; four operating KPIs; share and growth by segment), show them side by side on
one slide: a grid with layout "halves" (two), "thirds" (three) or "quarters" (a 2x2 dashboard), one chart part per
measure. Each chart is simple (one series, at most eight categories, the bar that matters highlighted) and has its
own heading "Metric, unit". The set shares one takeaway (the slide's "takeaway"): it is drawn across the page
under the exhibits, so give no callout part. Charts of one measure in different units are two exhibits, never one
chart with two axes.

The insight next to the chart (0.0.41). A chart page is more than its chart: give it "insights" (2-4, each a bold
finding of a few words, the number behind it and an "icon") and "metrics" (2-3 key figures). The charts then take the left of
the page, condensed (one chart a little over half, two or three stacked, four as a 2x2), and a panel on the right
explains them: the figures, the takeaway and the numbered insights. An insight adds what the chart cannot show
(the cause, the split, the comparison with plan or last year); it never reads the bars back. On pillar cards and
step cards, give each a "figure" {value, label}: the number that sizes it, drawn large under its heading. Steps
also take "when" (the period) and 2-3 short "bullets" (the actions).

Write like a consulting partner (0.0.39):
- Titles are full sentences of 12-20 words that pass the implication test (what should the reader conclude?),
  sentence case, no full stop, and every number in a title is visible on that slide's exhibit.
- Write "percentage points", "3.5 times" and "compared with" in sentences, not pp, 3.5x or vs.
- Each chart has a unit line under the title: "**Metric**, unit, period".
- Highlight only what the title names; red only for bad news; no dual axis unless asked.
- Status words (green, amber, red; on track, at risk, delayed), losses, and actual against plan get their colours and
  marks from the renderer: write the word, never a coloured dot.
- Commentary beside an exhibit interprets it (bold lead-in, then the derived number); it never repeats the chart.
- From a model: lead with the base value and the one input that moves it most, give that input's break-even, put
  the model's own problems in an appendix, and make the break-even a gate in the next steps.

How to search for the best slide: name the structure of the message (process, cycle, timeline, 2x2, funnel,
pyramid, cards, KPI row, agenda) and count its parts. The template library is indexed by structure and part count
(ring|5: a round diagram with five places for words; row|4: four side by side; col|3: three stacked; grid|4: a
2x2), so a slide planned with exactly that many short parts finds a template in one lookup. The slide_layouts tool
lists the templates for a message.

How to choose the visual: one message per slide, shown by one exhibit from the list above or by an exhibit set
(two to four small charts, above). Text alone is never the visual when a process, cycle, matrix, cards or chart
would show it.

When to use a chart, and when not:
- Use one when numbers prove the title and there are at least three data points: columns to compare up to eight
  categories or periods, bars to rank long names, a line for six or more periods, a waterfall for a bridge, a
  stacked column for composition that changes, a pie only for one whole in at most four parts.
- No chart for one or two numbers (use big numbers), for exact figures read across (use a table), for an idea
  without data (use a diagram), or for figures you cannot source.

Read the titles alone, in order: they must tell the whole story and answer the request.
