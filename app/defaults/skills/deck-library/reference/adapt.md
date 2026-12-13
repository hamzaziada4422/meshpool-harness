# Adaptation

Code: `engines/forge/assets/adapt.py`. The same plan is applied to the slot geometry (so `library_pick.fit` measures
the words against the shapes they will get) and to the drawn shapes (`component._place`), so the two never
disagree. Every operator is deterministic and keeps the asset native and editable.

## Order of preference

1. **Whole**: the slide as drawn, scaled into the body.
2. **Whole re-counted**: the same slide serving N items from an asset built for M.
3. **Part scaled**: one part of a slide, one uniform scale into the box.
4. **Parts composed**: two or three parts on the deck grid.
5. **Native**: the engine's own drawing.

## Operators

- **subset**: keep one part (a panel, the diagram without its side text) and drop the rest cleanly, connectors
  that pointed at removed shapes included.
- **scale and fit**: one uniform scale. When the box's aspect differs from the asset's by more than 15 percent
  (`ASPECT_SLACK`), the units are re-spaced along the series axis instead of stretching shapes, at most 1.8 times
  (`MAX_STRETCH`). A shape that spans the series (a rail, an arrow) is lengthened. Text never goes below the type
  floor; line widths and corner radii stay at deck sizes.
- **re-count**: rows and columns cloned or removed and re-spaced evenly; rings re-angled; pyramids and funnels
  re-sliced to equal heights with widths running from the top level to the bottom one; grids re-flowed to a
  balanced grid. Fewer units drop from the middle (the first and last keep their look); more units copy a middle
  one before the last. The safe range is the asset's `count_range` (`ops.recount_min` to `ops.recount_max`); a
  ring whose segments would have to change span is refused.
- **compose**: `boxes(n_parts, aspects, top, bottom)` gives deck grid regions: a wide first part over a band, side
  by side otherwise, the wider part taking two thirds; three parts in thirds.
- **restyle**: the theme colour mapping of `component.py` (near white to bg1, light tints to bg2, dark to tx1 or
  tx2, saturated hues to the accents), and the highlight on one unit.
- **swap**: icon and picture anchors filled through `icons.py` and `pictures.py`.

## Functions

- `plan(rects, units, kind, n=None, box_aspect=None, keep=None)` -> `{"place": {new_k: (src_k, x, y, w, h, rot)},
  "units": [[new_k, ...], ...]}` or None when it cannot be done safely. `kind` is `row`, `col`, `grid`, `ring`,
  `stack` or empty (no safe re-count). A clone of shape k for unit j gets the key `k + 100000 * (j + 1)`.
- `rects_of(item)` -> `{k: (x, y, w, h)}` of the item's prepared shapes (EMU).
- `to_structure(st, plan, pictures)` -> the structure of the adapted asset, for `library_pick.fit(..., st=...)`.
- `to_elements(kept, plan, CP)` -> the drawn shapes after the plan.
- `boxes(...)`, `highlight(placed, units, idx, CP)`.

## On a library slide

The planner writes the plan into the slide; you can write it too when you build a library slide by hand:

```json
{"archetype": "library", "item": "<library id>", "title": "...",
 "slots": {"17": "Plan", "18": "Build", "300018": "Run", "19": "Review"},
 "adapt": {"units": [[17, 4], [18, 5], [19, 6]], "kind": "row", "n": 4, "box_aspect": 2.4, "keep": null},
 "highlight": 2,
 "fallback": {"archetype": "process", "title": "...", "steps": ["Plan", "Build", "Run", "Review"]}}
```

- `slots` keys are the keys after the plan: a re-counted asset's cloned unit has clone keys (`300018` above is
  shape 18 copied for the third unit). Do not work them out by hand; take them from `scripts/adapt_place.py`.
- `adapt.units`: the shapes of each repeat unit, in order (the recipe's `units`). `kind`: the asset's
  `ops.recount_kind`. `n`: the units wanted (null keeps the asset's count). `box_aspect`: the target box's width
  over height (null: no re-spacing). `keep`: the shape keys of a part (null: the whole slide).
- `highlight`: the unit index (from 0) whose main filled shape takes accent1 (tx2 when every unit is already
  accent1). Only used with `adapt`.
- `even`: groups of equal slots, used instead of `adapt` for a whole slide drawn as is; a member filled unlike the
  others (a template's highlighted step) takes their fill.
- `fallback` is required in practice: it is drawn when the item cannot be used.

The item id lives only in the slide spec. It is never written into the deck (shape names, alt text, notes).

`scripts/adapt_place.py ASSET_ID --n 4 --units units.json --slide slide.json` prints such a slide dict for a
candidate, with the slide as written as its fallback.
