# Anchors

An anchor is one slot of an asset that the deck fills. `registry.anchors_of(asset_id)` returns them:

```
{"asset_id", "anchor_id", "role", "x", "y", "w", "h", "z", "capacity_chars", "capacity_lines",
 "min_pt", "max_pt", "align", "grp", "ord", "axis"}
```

- `anchor_id`: the shape's index in the item's top level shape order (the `k` that `slots` keys use), or `pic0`,
  `pic1`, ... for a picture.
- `x`, `y`, `w`, `h`: the box as a share of the asset's own box (0 to 1). For a part, of the part's box.
- `grp`, `ord`, `axis`: which aligned series the anchor belongs to, its place in it, and `row`, `col` or `grid`.
  -1 and an empty axis mean a loose anchor.

## Roles

`title`, `subtitle`, `body`, `bullet`, `label`, `number`, `kpi_value`, `kpi_label`, `icon`, `picture`, `chart`,
`table`, `logo`, `source`, `footnote`.

How a role is read: in the main series a run of numbers ("01", "Step 2") is `number`; with one word series its
slots are `body` (more than one line or a large box) or `label`; with several, the roomiest is `body` and the rest
`label`, or `kpi_value` when they hold large figures. Loose slots go by size and sample text.

## Capacity

`capacity_chars` and `capacity_lines` are measured with the deck's body font at the size the asset gets in the
deck's body (the item scaled into the body box, at most 1.6 times), inside the shape's insets. `max_pt` is that
size; `min_pt` is the type floor, 10 pt.

## The fill contract

1. Fill or hide every anchor. A text anchor gets the slide's own words; anything not filled is cleared and its
   empty shape removed. A number series is numbered in order. A picture anchor is filled through the picture
   cascade or the candidate is not used.
2. Never below `min_pt`. Type is never shrunk under 10 pt to make words fit.
3. Shorten once, then the next candidate. The planner first tries a name and its value on two lines, then on one.
   If the words still do not fit, cut them once (keep the finding, drop filler). If that fails, take the next
   candidate; do not shorten again.
4. Every item shows, in order. A layout that hides one loses the quality gate.
5. Sample text never reaches a slide: every text the slide does not give is cleared.

## How the words are matched

`library_pick.fit` takes the series whose length equals the item count, then gives each item's head, body and
value to the series with the right room: the roomiest takes the body, a shorter one the name, the one with the
largest type the value. A matrix reads in blocks (grid series only).

`slots` on a library slide: `{"<anchor_id>": "text"}` or `{"<anchor_id>": {"text": "...", "prov": ...}}`. For a
table anchor the value is a list of rows. Only the keys of anchors that exist are accepted.
