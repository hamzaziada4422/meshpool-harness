# Pictures

Code: `engines/forge/assets/pictures.py`. Pictures can be used on a slide: a picture anchor is filled by the
cascade below, or the layout that needs it is not used.

## The cascade

`pictures.get(query, w_in, h_in, budget=None, steps=(1, 2, 3, 4), library_paths=None)` tries the cheapest source
first and stops at the first picture that meets the anchor's size and aspect:

1. A picture already in the cache (`kb.cache_dir()`), free.
2. A picture from the user's files or a library (`library_paths`), free.
3. A stock picture, within the budget.
4. A generated picture, within the budget.

It returns `{"path", "source", "step", "license", "cost_usd", "credit"}`, or None when no step can fill the anchor
inside the budget. Pass `steps` to skip a source (for example `(1, 2)` when nothing may be bought).

## The 1 USD cap

One budget per deck: `pictures.Budget(cap_usd=1.0, per_image_usd=1.0)`, passed to every `get` call of that deck.
The deck never spends more than 1 USD on pictures in all. Do not make a new budget per slide or per call, and do
not raise the cap.

## After a picture is found

- `pictures.finish(path, w_in, h_in)` crops and sizes the file to the anchor (no stretching) before it is placed.
- Put the `credit` in the slide's source line or notes when its licence asks for attribution.
- Alt text says what the picture shows on this slide.

## When it returns None

Hide the anchor (the layout's picture box is removed), or take the next candidate without a picture slot. Never
leave a gray box, a placeholder icon or a stretched picture. Say in the answer which slides have no picture and why
(the cap was reached, nothing fitted).

## Script

```
python scripts/picture_get.py "warehouse aisle" --w-in 4.5 --h-in 3
python scripts/picture_get.py "team meeting" --w-in 6 --h-in 4 --steps 1,2 --library ~/Pictures --finish
```

It prints the result as JSON; with `--finish` it also sizes the file to the box. Each call makes its own budget,
so pass `--spent` with what the deck already spent (the sum of earlier `cost_usd`) to keep the 1 USD cap across
calls; once the cap is reached only the free steps 1 and 2 run.
