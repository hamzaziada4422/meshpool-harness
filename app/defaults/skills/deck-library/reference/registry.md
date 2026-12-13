# The registry

Code: `engines/forge/assets/registry.py` (with `signature.py`, `ids.py`, `adapt.py`, `look.py`).

## What is filed

- Every slide of the user's library, the shared library and the built-in library (`kb.roots()`).
- The house kit's cut slides and parts (`engines/office_kits/deck/house/library`, off with `MH_HOUSE_KIT=0`).
- The chart presets of every library, as `chart_style` assets (job chart, subtype type/grouping/direction).
- The icons: the bundled sets in `engines/icons` and each library's drawable icons.

Each library item gives one asset per level:

- `slide`: a whole layout.
- `part`: a piece that stands alone, cut at empty gaps or the main diagram without its side text.
- `unit`: one repeat element of a series (a step, a level).

## Three ids per asset

- `content_id`: BLAKE3 of the file bytes (BLAKE2b-256 when blake3 is not installed). A part or unit is the id of its
  parent plus the shapes it keeps.
- `struct_id`: the id of the normalised recipe (geometry on a fine grid, text as role tokens, colours as theme
  slots). Layouts that differ only in words or brand colours share one, and the better one is kept.
- `phash`: the 64 bit difference hash of the thumbnail. Two slides within 6 bits are near duplicates; the better one
  is kept (golden first, then label quality).

## Where it lives

Only under `kb.cache_dir()/registry`, never in a library:

```
registry/registry.db          SQLite: assets, recipes, anchors, ops, signatures, icons, pictures, usage,
                              vectors, misses, and an FTS5 index
registry/lookup.msgpack       signature -> ranked asset ids (lookup.json without msgpack)
registry/blobs/ab/cd/<id>.*   files written once, named by content id
```

A build is incremental: an item whose content id was filed with the same label and schema version is skipped. A
change of hash algorithm or schema version rebuilds from scratch.

## CLI

From the app folder:

```
python -m engines.forge.assets.registry build [--force]
python -m engines.forge.assets.registry lookup "process|5|light|chevrons|nodata|full|-|wide" [--text "title words"]
python -m engines.forge.assets.registry stats
python -m engines.forge.assets.registry bench
```

`scripts/registry_build.py` and `scripts/lookup.py` in this skill call the same functions from any folder.

## Functions

- `on()`: False when `MH_ASSET_REGISTRY=0` or no library holds items.
- `ensure()`: builds on first use; False when off or the build failed (the engine then draws natively).
- `build(force=False, progress=None, limit=None)` -> counts: `new_items`, `skipped_items`, `unreadable`, `assets`,
  `icons`, `seconds`.
- `lookup(sig, used=None, text="", limit=12, parts_for=None, steps=(1, 2, 3, 4, 5))` -> candidates, best first.
  `used` is a set of item ids already in the deck; `text` feeds the semantic step; `parts_for` is the list of part
  signatures of a grid slide (step 4).
- `asset(aid)` -> the asset row: `level`, `kind`, `job`, `count`, `count_range`, `density`, `visual`, `aspect`,
  `origin`, `quality`, `golden`, `license`, `item`, `parent`, `keep`, `signature`, `bbox`, ...
- `anchors_of(aid)` -> the anchors (see `anchors.md`).
- `ops_of(aid)` -> what can be done to it: `subset`, `scale`, `recount_min`, `recount_max`, `recount_kind`,
  `compose`, `picture_slots`.
- `recipe(aid)` -> the normalised recipe (`W`, `H`, `bbox`, `shapes`, `units`, `family`, `orient`, `pictures`).
- `semantic(text, job="", k=5)` -> `[(asset id, score)]`.
- `log_miss(sig, step, why)`, `record_usage(asset_id, deck_id, slide_no, outcome)` with outcome kept, edited or
  rejected, and `rerank()` to fold usage into the scores.
- `stats()` -> counts by level and kind, duplicates, anchors by role, signatures, icons, recountable assets.

## A candidate

```
{"asset_id", "item", "level", "step", "op", "reason", "count", "anchors", "ops", "keep", "origin"}
```

`op` is `whole`, `recount`, `part`, `part+recount`, `compose` (with `parts`: one candidate per part) or `semantic`.
Assets with quality 1 or lower, duplicates, chart styles and items in `used` are never returned.

## Rank inside a step

Golden adds 2, then the label quality (3 by default), then the usage score; a unit loses 0.5. The planner then
prefers more shared title words, fewer unused series, fewer loose slots.

## Switches

- `MH_ASSET_REGISTRY=0`: no registry; the planner uses the older item search.
- `MH_ASSET_REGISTRY_PICK=1`: the planner tries the registry when the item search fits nothing (off by default).
- `MH_ASSET_REGISTRY_SYNC=1`: a missing registry is built in the foreground, not in the background.
- `MH_LIBRARY_PICK=0`: no library step at all; every slide is native.
- `MH_LIBRARY_CHECK=0`: skip the side by side quality check (testing only).
