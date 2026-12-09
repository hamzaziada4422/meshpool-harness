# House card: the no-template path

The template for decks with no client template, built by `tools/make_house.py` from a consulting-grade editable deck. Every word is replaced by `Xxxx` text of the same length, every figure by `0`, chart data by scaled illustrative values, logos and flags by grey "Logo" and "Flag" slots. think-cell data, comments, edit history, speaker notes and file metadata are removed. A scan for client names and figures finds nothing.

| File | What it is |
| --- | --- |
| `house_neutral.pptx` | 19 slides, navy, "Your logo" placeholders. Rebrand it with the recipe below |
| `house_neutral_sheet.png` | Every slide on one image, numbered as below |
| `library/` | The same slides cut into 297 reusable pieces (see "Pieces, not pages") |
| `archetypes.json` | The archetype name of each slide, used by the library index |
| `assets/` | Logo placeholders and the plain closing background |

Slide size 16.46 x 9.25 in. Fonts: Segoe UI and Segoe UI Semibold. Install them before judging fit in renders; the sandbox substitutes Inter, which runs wider.

## Slides

Ids are shape ids in the house file. They stay the same after `make_house.py` or `keep_slides` builds a deck from these slides; profile again after `add_slide.py`.

| # | Archetype | Title id | Section no. id | Charts (id: type, series x points) | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Cover | 5 (title), 3 (subtitle), 2 (line in accent), 4 (date) | - | - | Group 6 is the client logo panel: place the client logo with `addimage` over it and delete 11, or delete 6 |
| 2 | Table of contents, four sections with icons | - | - | - | Four numbered rows; delete a row's shapes for three sections |
| 3 | Approach: four-step flow, hypothesis bar, verdict strip | 23 | 2 | - | Icons are SVG; swap with `iconpng` + `addimage` |
| 4 | Market size: stacked columns over time, two doughnuts, takeaways | 240 | 25 | 40: stacked 5x9; 34, 33: doughnut 1x3 | |
| 5 | Trend: highlighted columns, growth arrow, two side panels | 44 | 14 | 21: column 1x11 | Year labels under the chart are text boxes 23, 25 to 33, 18. Growth label 43. Six "Logo" slots in the top panel. Footer: source 11, hypothesis 19, status pills 10 and 12 |
| 6 | Framework: inputs plus process to output | 7 | 5 | - | |
| 7 | Two stacked column charts side by side | 52 | 5 | 132: stacked 4x6; 190: stacked 7x5 | Segment labels sit in think-cell style text boxes: fill them too |
| 8 | Segment stack with side callout panel | 235 | 236 | 141: stacked 7x6 | Six "Logo" slots |
| 9 | Scorecard: criteria rows with scores, player or country cards | 34 | 2 | - | Nine "Flag" or "Logo" slots |
| 10 | Market dashboard: KPI strip, charts, tables, status cards | 65 | 5 | 12, 28: bar 2x1; 138, 49: column 1x6 | Table 37 (6 x 3) |
| 11 | Prioritization: weighted criteria and a 2x2 matrix | 7 | 5 | - | Filled and rendered in the Path B test (`tests/house_spec.json`, slide 3) |
| 12 | Sizing bridge: chart to driver boxes and case examples | 11 | 8 | 3: column 1x6 | Two "Logo" slots |
| 13 | Key question and three answer columns | 21 | 30 | - | |
| 14 | Assessment table with colored status column | 95 | 96 | - | Built from shapes, not a table object: fill cell by cell |
| 15 | Benchmark: column chart, icon bullets, side table | 95 | 96 | 17: column 1x8 | Six "Logo" slots |
| 16 | Roadmap: three phases | 12 | 170 | - | |
| 17 | Section divider | - | - | - | One text box |
| 18 | Shortlist heat table with star ratings | 2 | 3 | - | |
| 19 | Closing | - | - | - | A plain background: add a "Thank you" box or the firm's contacts |

Slots that every content slide shares: the title (two lines at 20 pt, about 100 characters a line, first clause bold), the section number (two digits), and on most slides a source line and a footer note.

## Rules that come with this template

- Titles: write the takeaway as a full sentence. Put the finding in the first run (bold) and the implication in the second (regular). Sentence case; no small caps or capitals.
- Keep each label within about 20 percent of the sample text's length. `fitcheck --baseline` flags labels that grow sideways into icons (WIDER) and text that needs more lines than the design allows.
- "Logo" and "Flag" slots: replace them with real logos and flags (`addimage`, then delete the slot), with names in the slot's text, or delete them. `leftovers` lists any left behind.
- Chart highlight colors stay by position (first bars dark, last bar bright on slide 5). Pass `point_colors` with theme slots (`accent1`, `accent2`) to move a highlight; theme slots follow a rebrand, hex values don't.
- Axis bounds fixed for the sample data are freed by `fill` when new data exceeds them. Check the growth arrow and label still sit right above the bars.

## Rebrand recipe (house_neutral to any brand)

```bash
python3 tools/make_house.py house/house_neutral.pptx --slides 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19 \
  -o house_acme.pptx --rehue 7A1F3D \
  --swap ppt/media/image3.png=acme_logo_white.png \
  --swap ppt/media/image8.png=acme_logo_color.png
```

- `--rehue` turns the brand color family (theme, shapes, charts, SVG icons and single-hue pictures) to the new hue and keeps every color's lightness, so the dark-to-light ladder survives. Use the brand's darkest primary color.
- Picture parts: `image3.png` is the cover logo (white on the dark cover, 2.8:1), `image8.png` the footer logo on content slides (1.7:1). Supply PNGs with transparency at those aspect ratios. `image10.jpeg` is the closing background.
- An exact second color (an accent outside the brand family) goes through `--palette OLD=NEW`.
- Theme fonts: edit `<a:latin typeface>` in the theme's major and minor fonts for a brand font, then run `fitcheck` with that font installed.
- Render the result and look at the cover, a divider, a chart slide and the closing slide before using it.

## Pieces, not pages

The template is also a parts bin. `library/` holds every slide cut three ways:

| Scope | Count | Examples |
| --- | --- | --- |
| `full_slide` | 19 | Each slide above |
| `partial_slide` | 49 | KPI rows, side panels, chevron flows, criteria lists, matrices, takeaway boxes |
| `shape` | 229 | Single arrows, chevrons, double chevrons, cards, icons, connectors |

Any piece goes onto any slide:

```bash
python3 tools/deckkit.py search --kb house/library --text "chevron" --scope shape --limit 12 --sheet cands.jpg
python3 tools/deckkit.py place deck.pptx house/library/components/shape_basic/house_neutral_s006_c18.pptx \
  --slide 7 --x 8.4 --y 4.6 --w 0.6 --h 0.7 -o deck.pptx
python3 tools/deckkit.py profile deck.pptx -o profile.json     # ids of the placed shapes, then fill them
```

Search words: the archetype of the source slide, the category (`kpi_metrics`, `matrix_framework`, `process_flow`, `chart`, `comparison`) and the shape kinds inside the piece (`arrow`, `double arrow back and forth`, `chevron`, `rounded box card panel`, `circle`, `star rating`). House pieces rank first in search because they hold no client text. Pieces take the theme of the deck they land in.
