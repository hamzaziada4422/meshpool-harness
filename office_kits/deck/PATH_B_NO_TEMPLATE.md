# Path B: no template supplied

Use this path when the request comes with no .pptx template. The deck still has to look like the exemplars, so it isn't drawn from nothing: it's built from a house template cut from a consulting-grade editable deck, then filled exactly as Path A fills a client template.

## Why not draw it from scratch

An earlier no-template approach generated slides with pptxgenjs from a brand file. They were correct and plain, and the reviewer rejected them. Every polished slide in the exemplars depends on details a generator doesn't reproduce: panels with header tabs, icon rows, highlighted bars, growth arrows, status pills, source and hypothesis footers, consistent title runs. A house template carries all of those, already balanced. The research behind Path A (edit reference slides, don't generate) applies here too.

## The steps

```
Pick the house file → Rebrand → Storyboard on house archetypes → Structure → Place pieces → Fill → Checks with --baseline → Render and compare → Deliver
```

### 1. Pick the house file

Start from `house/house_neutral.pptx`. Read `house/HOUSE_CARD.md`: the 19 archetypes, the ids of their main slots, the logo parts and the rules that come with the template. Look at `house/house_neutral_sheet.png`.

For a deck type the house file doesn't cover (an equity research note, a valuation book), build another house file from an editable deck you own with `make_house.py` (see "Making another house file").

### 2. Rebrand

Follow the recipe in `house/HOUSE_CARD.md`: `make_house.py --rehue <brand color>` plus `--swap` for the cover logo, footer logo and closing background. No brand at all: keep the navy look and replace the "Your logo" marks with the organization's name, or delete them. Render the cover, a divider, a chart slide and the closing slide before going on.

Fonts: the house files use Segoe UI. If the brand has its own font, change the theme fonts in `ppt/theme/theme*.xml` (`<a:latin typeface>` in major and minor) before filling, then run `fitcheck` with that font installed.

### 3. Storyboard on house archetypes

Write the storyboard (`templates/storyboard.md`) as in Path A Phase 2, but the "source" column names a house slide number or a library piece. One house slide can serve several storyboard slides; one storyboard slide can combine pieces from several house slides.

If no house slide fits a storyboard slide:
1. Take the closest house slide and swap or add pieces from `house/library` (step 5).
2. Then look in any other slide library you have indexed (the harness's own slide library, a slide engine KB).
3. Only then draw with native shapes, to `DESIGN_STANDARD.md`.

### 4. Structure

Build the deck's slide list from house slides in storyboard order. Repeats come from `add_slide.py`:

```bash
python3 -c "import sys; sys.path.insert(0,'tools'); import make_house as m; m.keep_slides('house_brand.pptx', [1,2,5,5,11,13,16,17,19], 'structured.pptx')"
```

`keep_slides` keeps the listed slides in that order, unhides them, and drops the rest. A slide listed twice is kept once: duplicate it afterwards with the pptx skill's `add_slide.py` (Path A Phase 3), then `clean.py`. Profile the result:

```bash
python3 tools/deckkit.py profile structured.pptx -o profile.json
cp structured.pptx baseline.pptx      # the unfilled deck: every check compares against it
```

### 5. Place pieces

A house slide isn't fixed. Delete the parts the story doesn't need and bring in pieces from any other house slide:

```bash
python3 tools/deckkit.py search --kb house/library --text "double arrow back and forth" --limit 12 --sheet cands.jpg
python3 tools/deckkit.py place structured.pptx house/library/components/<category>/<id>.pptx --slide 4 --x 8.4 --y 4.6 --w 0.6 --h 0.7 -o structured.pptx
python3 tools/deckkit.py profile structured.pptx -o profile.json
cp structured.pptx baseline.pptx
```

Look at the thumbnail sheet before choosing. Keep the grid: place pieces on the same left edges, gutters and baselines as the slide's own shapes.

### 6. Fill

Exactly as Path A Phase 4: a `spec.json` by shape id, then `deckkit fill`. The test spec in `tests/house_spec.json` is a worked example on house slides 1, 5, 11 and 19.

What matters most on house slides:
- Every `Xxxx` box gets real text or is deleted. Sample text shows the length the design expects; stay within about 20 percent.
- Titles: the bold first run holds the finding, the regular second run the implication.
- "Logo" and "Flag" slots: real images (`addimage`), names, or delete.
- Charts: new data through `fill`; text boxes that act as axis labels, segment labels or growth labels are filled as text.
- Footers: source line, hypothesis or note line, status pills. Fill or delete each one.

### 7. Checks

```bash
python3 tools/deckkit.py fitcheck out.pptx --baseline baseline.pptx
python3 tools/deckkit.py idmap baseline.pptx --slide 4 -o ids4.png   # every slot's id drawn on the slide
python3 tools/deckkit.py leftovers baseline.pptx out.pptx
python3 tools/deckkit.py integrity baseline.pptx out.pptx
python3 tools/deckkit.py overlaps out.pptx --baseline baseline.pptx
python3 tools/deckkit.py numbers out.pptx
python3 /mnt/skills/public/pptx/scripts/office/validate.py out.pptx --original baseline.pptx
```

`--baseline` matters more here than in Path A: house slides contain boxes the design lets text spill from (labels under an icon, notes below a heading). `fitcheck` only flags text that needs more room than the sample did, and flags labels that grew sideways (WIDER). `leftovers` lists any `Xxxx` text, number placeholder or "Logo" slot still in the deck.

### 8. Render and compare

Render every slide and put each beside its house slide and the exemplar page of the same archetype (`DESIGN_STANDARD.md` section 2). The bar: a reader can't tell which deck was made from a client template and which from the house file. Then Path A Phases 7 and 8: at most two fix rounds, deliver with open items.

## Making another house file

```bash
python3 tools/make_house.py SOURCE.pptx --slides 1,4,7,... -o house/house_<name>.pptx --neutralize --prune-layouts --card house/house_<name>_card.md
```

What `--neutralize` does, so the file never carries client data:
- Text, table cells, think-cell labels (fields) and chart category and series names become `Xxxx` text of the same shape; digits become 0. Years on chart axes stay.
- Chart values are scaled by a random factor per chart, with jitter, so shapes survive and figures don't.
- Logos (wide or multi-colored pictures) become grey "Logo" boxes; flags (small pictures outside the brand's colors) become "Flag" circles.
- Speaker notes, comments, think-cell data frames and tags, edit history, slide-title lists and document properties are removed. All-caps and small-caps styling is removed.

Then check it yourself: grep every part of the file for the client's name, its products, its markets and a few of its figures (`selftest.sh` shows the pattern), render it, and remove any slide whose design only made sense for that client. Cut it into pieces for search:

```bash
python3 <slide_engine>/engine/extract_source.py house/house_<name>.pptx house/library house_<name>
find house/library/slides house/library/components -name '*.pptx' > list.txt
python3 <slide_engine>/engine/thumb_batch.py list.txt house/library/thumbs
python3 tools/enrich_house_index.py house/library/index/house_<name>.jsonl <source deck index>.jsonl --slides <same list> --archetypes house/archetypes_<name>.json
python3 tools/build_exemplar_index.py house/library house
```

`enrich_house_index.py` copies categories from the source deck's index (which was classified on real words) and adds shape kinds to the search text, without copying client text.
