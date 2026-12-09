# Library guide: pieces, slide libraries and icons

The agent reuses designed parts before drawing anything, and always looks at thumbnails before choosing.

| Source | What it holds | Where |
| --- | --- | --- |
| **House library** | The house template cut into 297 pieces: 19 whole slides, 49 multi-shape blocks (KPI rows, side panels, chevron flows, criteria lists, matrices, takeaway boxes) and 229 single shapes (arrows, double chevrons, cards, icons, connectors). No client text | `house/library/` |
| **Other slide libraries** | Any library in the same format (`library/components.db`, `thumbs/`, `slides/`, `components/`), for example a slide engine KB or the harness's own slide library once indexed | Pass each with another `--kb` |
| **Icons** | Any SVG or PNG icon folder | Indexed once with `deckkit icons` |

Charts aren't copied from a library as finished pictures: a piece's native chart gets new data through `fill`, so its styling stays and its numbers are yours.

## 1. Finding a piece

```bash
python3 tools/deckkit.py search --kb house/library --text "chevron" --scope shape --limit 12 --sheet cands.jpg
python3 tools/deckkit.py search --kb house/library --category kpi_metrics --scope partial_slide --sheet cands.jpg
```

Search words are the source slide's archetype, the category (`kpi_metrics`, `matrix_framework`, `process_flow`, `chart`, `comparison`, `timeline_roadmap`) and the shape kinds inside the piece (`arrow`, `double arrow back and forth`, `chevron`, `rounded box card panel`, `circle`, `star rating`). Look at the sheet, then choose.

A piece is generic once it's out of its slide. The double chevron between two panels on the framework slide works between any two panels; the KPI row from the dashboard works on a summary slide. Pick by what the visual does, not by which slide it came from.

How to choose:
1. Start from the storyboard row's visual and the matching archetype in `DESIGN_STANDARD.md`.
2. House pieces first, so shapes look related. Then other libraries.
3. Reject anything that breaks the design standard (gradients, 3D, clip art, decorative stripes).

## 2. Using a piece

```bash
python3 tools/deckkit.py place deck.pptx house/library/components/<category>/<id>.pptx --slide 7 --x 8.4 --y 4.6 --w 0.6 --h 0.7 -o deck.pptx
python3 tools/deckkit.py place deck.pptx house/library/slides/house_neutral/s011.pptx --slide 4 --x 0 --y 0 --w 16.46 --h 9.25 --clear -o deck.pptx
python3 tools/deckkit.py profile deck.pptx -o profile.json      # ids of the placed shapes, then fill them
```

`place` scales the piece into the box, copies its pictures and charts with it, drops think-cell tags, and with `--palette OLD=NEW` recolors hex colors. Theme colors in the piece take the target deck's theme automatically. Keep the grid: place on the same left edges, gutters and baselines as the slide's own shapes. After placing, run `overlaps --baseline` against the deck before the placement.

## 3. Icons

```bash
python3 tools/deckkit.py icons /path/to/icons --index icons.jsonl                 # once
python3 tools/deckkit.py icons icons.jsonl --query "growth chart" --style line    # search
python3 tools/deckkit.py iconpng /path/to/icons/line/chart-growth.svg --color 082A41 --bg FFFFFF -o i_growth.png
python3 tools/deckkit.py addimage deck.pptx i_growth.png --slide 6 --x 0.5 --y 1.5 --w 0.35 --alt "Growth" -o deck.pptx
```

- One style per deck (line or filled), matching the template's existing icons.
- `iconpng` recolors a one-color SVG and flattens it onto the background it will sit on: `--bg` is the panel or card fill, not white, on tints and dark headers.
- Sizes: 0.3 to 0.45 in in panel headers, 0.5 to 0.7 in in ringed circles.

## 4. Adding a deck to a library

```bash
python3 <slide_engine>/engine/extract_source.py new_deck.pptx house/library house_newdeck --max-per-slide 25
find house/library -name '*.pptx' -newer house/library/library/components.db > list.txt
python3 <slide_engine>/engine/thumb_batch.py list.txt house/library/thumbs 60 320
python3 tools/build_exemplar_index.py house/library house
```

Only decks you own, and only after `make_house.py --neutralize` when they hold client material.
