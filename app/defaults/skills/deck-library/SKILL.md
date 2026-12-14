---
name: deck-library
description: Build deck slides from the slide asset registry, one index over every layout, part, chart style and icon in the built-in, shared and user slide libraries and the house template kit. Use when a pptx deck should take a proven layout or visual instead of a native drawing, when you need to find a library layout for a slide (a process, cycle, pyramid, timeline, matrix, agenda or text blocks), fit the slide's words into its anchors, adapt it (re-count, take a part, compose parts), pick one icon set for the deck, or fill a picture or image slot through the picture cascade with its 1 USD cap. Also use to rebuild or inspect the registry, or to see why a slide was drawn natively.
---

# Decks from the slide library

The registry files every library slide, part, unit, chart style and icon once, under one signature, and answers
"which asset fits this slide" in one lookup. The deck engine already asks it for you: write slides as usual with
`make_deck`, `add_slides` or `revise_slides`, and a slide whose structure a library asset shows is drawn from it,
natively and in the deck's theme. This skill says how that choice works, how to steer it, and how to check it.

## When to use

- A deck where the polish of a real layout matters (process, cycle, pyramid or funnel, timeline, matrix, venn,
  agenda, two to five text blocks).
- A slide came out native and you want to know why, or which library asset would fit it.
- You fill a supplied template or the house kit (`deck-template-fill`, `deck-house-template`) and no slide of it
  fits: look the slide up here before you draw shapes by hand.
- You need icons that match across the deck, or a picture for a picture slot.
- The libraries changed (an import, a new shared set) and the registry needs a rebuild.

Not for: charts with the deck's own numbers (they take a library chart style by kind, nothing else), tables and
gantt charts (always native), and TAM, SAM and SOM funnels (always the native market sizing diagram).

## Sketch first

Before any search, each content slide is sketched (`engines/forge/sketch.py`, `MH_SKETCH=0` turns it off):

1. **Zones.** The exhibit gets the body, and the slide's notes go to the right or, for a long row of five or more
   parts, below.
2. **Needs.** What the exhibit is (process, timeline, matrix, comparison, figures...), how many parts, one icon
   noun per part where the structure takes icons, and the most words a part carries. Charts and tables are
   drawn by the engine.
3. **Search.** Every library (built-in, online, the user's) is searched for layouts labelled as that structure with
   exactly that part count, words in every part, a plain look and no drawn pictures, ornaments or sample-data
   marks (Harvey balls, a zigzag between columns, a list of bars inside each part). Each find is fit-checked
   against the exhibit box.
4. **Pick.** The fitting finds go first in the picker below, and a layout the user imported (not labelled yet)
   still competes under the old checks.

`python -m engines.forge.sketch slides.json out.png` draws the sketch, the needs and the top finds for a deck.
In a build, one model call names a concrete icon for every list item that takes one.

## How a slide finds its asset

Each slide gets a signature, and the registry tries these steps in order. The first step with a candidate that fits
wins; inside a step the best by title words, unused series, golden flag and label quality wins.

1. **Exact signature.** A whole slide filed under the same key. Same structure with other slots or aspect counts
   here too.
2. **Re-count.** Same job and visual, a different item count, and the slide's count is inside the asset's safe
   count range (for example a 4 step process served from a 5 step one).
3. **Part.** A piece of a slide that holds the structure (the diagram without its side text, one panel), scaled
   into the body, re-counted when it must be.
4. **Compose.** For a grid slide: one part per piece, placed on the deck grid with shared margins and gutters.
5. **Semantic.** Similar purpose and look: text vectors of the slide's title mixed with the perceptual features of
   the best text hit.
6. **Miss logged.** Nothing fits: the slide is drawn natively, and its signature, the step reached and why each
   candidate failed go to the registry's misses table.

The planner runs the item search first, then steps 1 to 3 for a slide the search did not fit
(`library_pick.choose_registry`, `MH_ASSET_REGISTRY_PICK=0` turns it off), then the native slide. Inside a native
grid slide, a process, timeline or figures part takes a library layout in its own box the same way: an item that
fits as drawn, else a layout re-counted to the part and re-spaced to the box (`library_pick.pick_part`,
`MH_LIBRARY_PARTS=0` turns it off). A slide or part from the library that fails a layout check is drawn natively
on the build's second pass. When the native drawing is no better (as empty, as many findings), the library
layout goes back and the rewrite fills it (`library_pick.restore`, `MH_LIBRARY_RESTORE=0` keeps it native). Build a deck by hand from the scripts below whatever the setting.

## The signature

```
job|count|density|visual|data|scope|slots|aspect
process|5|light|chevrons|nodata|full|-|wide
```

- `job`: process, cycle, pyramid, timeline, matrix, venn, agenda, text, chart, table, kpi, org, tree, gantt.
- `count`: items (steps, levels, blocks). `density`: empty, light, medium, dense (characters per item).
- `visual`: plain, chevrons, loop, venn, icons, bars. `data`: data or nodata.
- `scope`: full (the whole body) or part (beside a takeaway or bullets).
- `slots`: anchors beyond plain text, sorted and comma separated (`icon,number`), or `-`.
- `aspect`: the target box, tall, square, wide or xwide.

The first six fields are the legacy `slide_index` key, so `signature.prefix(sig)` works with older code. Build a
signature from a slide dict with `signature.of_slide(slide)`; never type one from memory when you have the slide.

## Adaptation order

Prefer the least change. In order: **whole** slide as drawn, **whole re-counted** (rows and columns cloned or
dropped and re-spaced, rings re-angled, pyramid and funnel levels re-sliced to equal heights, grids re-flowed),
**part scaled** (one uniform scale into the box; units re-spaced along the series axis when the aspect differs by
more than 15 percent, never stretched), **parts composed** (two or three parts on the deck grid), then **native**.
Every operator is deterministic and keeps shapes native and editable. Text never goes below 10 pt.

A library slide carries the plan as data: `"adapt": {"units", "kind", "n", "box_aspect", "keep"}` and an optional
`"highlight": <unit index>` that puts accent1 on one unit. See `reference/adapt.md`.

## Anchors are the fill contract

Every slot an asset offers is an anchor with a role (title, body, label, number, kpi_value, kpi_label, icon,
picture, chart, table, ...) and a capacity in characters and lines, measured with the deck's font at the size the
asset gets on the page.

- Fill or hide every anchor. An empty anchor is not allowed to show: give it text, or the engine clears it and
  drops its empty shape. Never leave sample text.
- Never set text below the anchor's `min_pt` (10 pt) to make it fit.
- If the words do not fit, shorten them once. If they still do not fit, move on to the next candidate. Do not
  shrink type, do not cut words mid sentence, do not shorten a second time.
- Every item of the slide must show. A layout that drops one loses to the native slide.

See `reference/anchors.md`.

## Quality gate

A candidate is used only when all of this holds:

- Every text fits its shape at the layout's size on the page (nothing cut), and the scale is at least 0.45.
- The asset fills at least two thirds of the box's width and height, and what shows spans at least 75 percent of
  its height and 60 percent of its width.
- Drawn alone next to the engine's own drawing of the same slide (`libcheck.compare`), it passes every check the
  native slide passes, breaks no density cap the native slide keeps, shows every item, has no decorative arrow
  against the diagram's order, no gray or ghost tint leftovers, no more empty space, and type sizes inside the
  deck's scale.
- It is not used on another slide of the same deck.

Up to six candidates are measured per slide, then the native slide is kept. Look at every rendered slide after
the build (`scripts/deck_check_look.py`, or `check_deck` and the review tools). A slide you have not looked at is not
finished.

## Icons

One icon set and one style per deck. Choose the set once from the deck's subject words, then ask every icon from
that set:

- `icons.deck_set(words, style=None)` gives the set name for the deck.
- `icons.get(query, set_name=..., color_hex=..., px=96)` gives `{"icon_id", "set", "name", "svg", "path",
  "license"}` or None. Use a theme colour, not a hard coded hex, unless the brand asks for one.
- `icons.one_set_ok(ids)` checks a deck's icons all come from one set. Fix any slide that breaks it.
- No match in the set: pick a plainer word, or drop the icon slot. Do not mix sets.

`scripts/icon_get.py` wraps these. See `reference/icons.md`.

## Pictures

Pictures can be used. A picture anchor is filled by the picture cascade, cheapest first, and the deck's spend is
capped at 1 USD in all (one `pictures.Budget` per deck, `cap_usd=1.0`):

- `pictures.get(query, w_in, h_in, budget=..., steps=(1, 2, 3, 4), library_paths=None)` gives
  `{"path", "source", "step", "license", "cost_usd", "credit"}` or None.
- `pictures.finish(path, w_in, h_in)` crops and sizes the file to the anchor before it is placed.
- None means no step could fill it inside the budget: hide the anchor, or take the next candidate without a
  picture slot. Never stretch a picture or leave a gray box.
- Put the `credit` in the source line or the notes when the licence asks for it.

`scripts/picture_get.py` wraps these. See `reference/pictures.md`.

## Hard rules

- The built-in library is read-only. Never write, rename or delete anything in it.
- Every registry file, cache, thumbnail and contact sheet goes in `kb.cache_dir()` (the registry under
  `kb.cache_dir()/registry`), never in a library folder, the app or the repo.
- No library file name, item id, asset id or library name may reach a deck: not in shape names, alt text, notes or
  file properties.
- Sample text and sample numbers from a library asset never reach a slide. Every number comes from the user's files
  or a cited source.
- Licensed files (library slides, think-cell material, icon set files, stock pictures) are never copied into a
  deliverable as files. They are drawn as native shapes in the deck's theme, or placed as a sized picture under its
  licence.
- With every library off (`MH_ASSET_REGISTRY=0`, `MH_LIBRARY_PICK=0`, or no library holds items) the engine draws
  exactly what it drew before. Do not work around that.
- Plain words, sentence case, no em dashes, no text typed in capitals.

## Scripts

Run them from any folder with the app's Python; each one prints JSON or paths and has `--help`.

| Script | What it does |
|---|---|
| `scripts/registry_build.py [--force] [--stats]` | build or update the registry, or print its counts |
| `scripts/lookup.py SIGNATURE` or `--slide slide.json` | candidates in lookup order, with step, op, reason, anchors |
| `scripts/adapt_place.py ASSET_ID [--n N] [--units units.json]` | the adaptation plan, and whether the words fit |
| `scripts/icon_get.py QUERY --words "deck subject"` | one icon from the deck's set |
| `scripts/picture_get.py QUERY --w-in 4 --h-in 3` | a picture through the cascade, within the cap |
| `scripts/deck_check_look.py deck.pptx` | renders every slide to PNG and runs the deck checks |

The registry rebuild from the app folder is also `cd app && python -m engines.forge.assets.registry build --force`.

## Reference

- `reference/registry.md`: what is filed, where it lives, the CLI, `lookup` and its candidate fields.
- `reference/anchors.md`: roles, capacity, the fill contract in detail.
- `reference/adapt.md`: the operators, the `adapt` and `highlight` keys of a library slide.
- `reference/icons.md`: one set per deck, the icon calls.
- `reference/pictures.md`: the cascade, the budget, finishing a picture.
- `reference/licensing.md`: what each source may be used for, and what never leaves this computer.

## If a step fails

Read the message and fix the one thing it names, then retry that step once. The registry off or empty is not an
error: the deck is drawn natively. LibreOffice missing means the look check could not run: say so in one sentence,
it is not a pass. Never hand over a deck with sample text, an empty anchor or a gray picture box.
