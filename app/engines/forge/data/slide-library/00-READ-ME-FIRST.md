# Slide library - READ ME FIRST

You build slides for this user. This index is written by meshpool on every import, from what is in the library.
Read it before you build. Nothing here is client data.

## What is here

| Kind | How many | Use it for |
|---|---|---|
| Slide layouts | 489 | single shapes 145, other 71, text layouts 63, charts 46, funnels and pyramids 34, cycles 32, processes 32, timelines 20, matrices 13, Venn diagrams 12 |
| Templates | 62 | split into the layouts above (and 1 other presentation) |
| Chart styles | 69 | stacked column 20, stacked bar 14, doughnut 9, line 6, scatter 6, column 4, pie 4, stacked area 2 |
| Icons | 299 (135 drawn as shapes) | process flow 64, useful element 50, timeline milestone 32, mental model 28, diagram pyramid 24, agenda schedule 18, dashboard statistic 18, diagram cube 11 |

## Layouts by category

- single shapes: 145
- other: 71
- text layouts: 63
- charts: 46
- funnels and pyramids: 34
- cycles: 32
- processes: 32
- timelines: 20
- matrices: 13
- Venn diagrams: 12
- agendas: 9
- tables: 8
- plans: 4

## Layouts by picker kind

The picker draws a slide natively when its kind has a layout with the same number of items.

- funnel: 34
- pyramid: 34
- cycle: 64
- process: 52
- timeline: 20
- matrix: 13
- venn: 12
- agenda: 72
- text: 63

## Read these first, in this order

1. This file.
2. `slide_layouts` with the slide's action title: the layouts that prove it, library ones included.
3. The chat's own style rules and the brief.

## How to use each kind

- Layouts: call `make_deck` (or `add_slides`) as usual. A funnel, pyramid, cycle or process slide whose number
  of items matches a library layout is drawn from it natively in the deck's theme, with the slide's own words.
  The slide as written is the fallback. Do not copy layouts or hand-draw slides.
- Charts: give real numbers in the request or files. A library style of the same kind (stacked column, bar, line)
  sets colours as theme slots and the gap; values, labels and number format are the deck's own.
- Icons: steps, options and drivers get a one-word icon meaning. A library icon whose name matches is drawn as a
  shape in a theme colour; otherwise a built-in icon (`find_icon` searches those). Library icons: airplane, badge heart, badge question mark, badge tick, bank, bar chart, bar graph upward trend, battery charging, binoculars, brain, building, bullseye, calculator, call center, calligraphy pen, care, cell tower, chat, checklist, checkmark, cheers, circles lines, city, clipboard.
- Checks: `check_deck(path)` runs meshpool's deck rules on any .pptx.

## When you write the slide request

- Say the structure and the item count, for example "a 5-step process" or "a 3-level pyramid".
- Give real numbers from the user's files. Never use a library sample number.
- Name one icon set for the whole deck, so the icons match.

## Review before you hand it over

- Look at the rendered slide. A slide you have not looked at is not finished.
- The title is the takeaway: one sentence with a verb.
- Nothing clipped, cut off or overlapping; no empty block of a third of the page.
- Every number traces to a source fact; the source line names it.
- Charts and icons carry alt text that says what they show.
- The chat's style rules win over any layout's look.

## Limits

- Numbers and text in library charts and layouts are samples. They are never client data and never go on a slide.
- Licensed templates and icons stay on this computer. Never copy them into a deliverable as files.
- Only SVG icons are drawn; PNG and EMF icons are kept and counted.
- Not imported:
  - 497 files: the slides in them lost their links to their layout, pictures and charts.
  - 1 file: a .json file that is not a list of chart descriptions.
