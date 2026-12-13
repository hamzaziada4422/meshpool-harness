# Icons

Code: `engines/forge/assets/icons.py` (the bundled sets live in `engines/icons`; the registry also files each
library's drawable icons with their keywords).

## One set per deck

Icons on a deck come from one set and one style. Mixed sets (a thin outline next to a filled glyph) read as
careless and fail review.

1. Pick the set once, from the deck's subject words: `icons.deck_set(words, style=None)` -> set name. Pass a style
   (outline, filled or duotone) only when the brand or template asks for one.
2. Ask every icon from that set: `icons.get(query, set_name=name, color_hex="currentColor", px=96)` ->
   `{"icon_id", "set", "name", "svg", "path", "license"}` or None.
3. Check the deck: `icons.one_set_ok([icon_id, ...])` is True when every id is from one set.

`icons.normalize(svg)` returns the cleaned SVG that is drawn.

## Rules

- One concept per icon, a plain word for the query ("growth", "risk", "team"), not a sentence.
- No match in the deck's set: try a plainer word once, then drop the icon slot for that item (and for its
  siblings, so the series stays alike). Never pull that one icon from another set.
- Colour: a theme colour of the deck (`currentColor` lets the shape's fill decide). Hard coded hex only when the
  brand asks for it.
- Every icon carries alt text that says what it means on the slide, not the icon's file name or id.
- Icon set files and their licences stay where they are; the deck gets the drawn shape or one media part per
  variant, never the set's files.

## Script

```
python scripts/icon_get.py growth --words "retail growth strategy"
python scripts/icon_get.py risk --set lucide --color 1E5BD8 --out /tmp/icons
python scripts/icon_get.py --check lucide:rocket lucide:users tabler:flag
```

It prints the result as JSON (the SVG text left out unless `--svg`), and with `--out` writes the SVG there.
