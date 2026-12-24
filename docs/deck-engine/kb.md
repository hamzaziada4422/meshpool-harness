# The slide knowledge base

A private library that Forge can use to study what strong slides look like. It holds:

- 132 reference decks from consulting and financial services firms (PDFs, and picture-slide copies).
- 7,252 slide items cut from free template packs: full slides, partial slide blocks and shape clusters.
- A thumbnail per item, a SQLite index, and style profiles of the reference decks.

It is never part of this repo. Forge works the same without it.

## The built-in slide library

meshpool ships a slide library: `app/engines/forge/data/slide-library` (489 slides, 299 icons, 69 chart styles; think-cell
material included with think-cell's permission, see its `NOTICE.md` and `THIRD_PARTY_NOTICES.md`). It is the one library
that may be in the repo. It is read-only and always on: `kb.roots()` lists it after the user's own library, every item
says where it comes from (`origin`: "yours" or "built-in"), and nothing writes inside it, because a signed Mac app breaks
when a file is added to it. Thumbnails and caches for it go to `<data folder>/slide-library-cache`. `meshpool library
add` keeps writing to the user's folder; `meshpool library list` shows the source of every imported file, and removing a
built-in file or the built-in library is refused with a plain message. When `MESHPOOL_KB` is set it is the only library,
as before; `MESHPOOL_BUILTIN_KB=off` turns the built-in one off (tests use it to start from an empty library). A slide the
built-in library already has is not added again from the user's import. The library step still uses a layout only when
it passes the checks the native slide passes.

## The user's slide library

Every user can have a slide library of their own, and every deck meshpool builds uses it. It is on by default:

- It lives in the data folder, `<data folder>/slide-library` (`config.home()`), never in the repo or the app. `MESHPOOL_KB`
  still overrides the place. When the folder is missing or holds no slide, Forge behaves exactly as without it.
- A user adds a folder or a .zip from Settings, Slide library (choose a folder, or type a path), or with
  `meshpool library add PATH`. `meshpool library` shows the counts; `meshpool library remove` deletes a library meshpool
  made. The import runs in the background with progress and adds only files whose bytes it has not seen.
- What it takes: `.pptx` and `.potx` (a template is split into its slides; each slide is an item, deduplicated by its
  structure; a "Keywords:" line and help boxes above the slide edge are stripped, the keywords kept for search; a file
  whose slides lost their links to their layout and pictures is counted as not used, with the reason), `.svg`, `.png`
  and `.emf` icons (named by the SVG's own id or title, else the file name; tags from the file and folder names; only
  SVGs are drawn, as native shapes), and chart presets from native chart parts and from a charts `.json` (type,
  grouping, direction, series count, colours, number format, data labels).
- Every import writes `00-READ-ME-FIRST.md` into the library folder (never the repo): an index for the slide agent,
  under 4 KB, made from what is there (layouts by category, templates, chart styles by type, icons by theme), how
  to use each kind with meshpool's tools, the review checklist, and the limits (sample numbers are never client data,
  licensed files stay local, what was not imported and why). A compact form goes into the storyline prompt
  (`build.layout_catalogue`), the `slide_layouts` tool and the `make_deck` and `add_slides` tool descriptions.
- Thumbnails come from the LibreOffice the app uses (the bundled one), run through `lo_run.run_soffice` in a throwaway
  profile; every file is written in the library folder or the system's temporary folder.

How a build uses it:

- The planner (`library_pick.py`, called from `render.plan_forms`) looks for a layout with as many parts as the slide has,
  or one that can be re-counted and grown to the page (`library_fit.py`), whose shapes hold every word. The slide as
  written is the fallback. `MH_LIBRARY_PICK=0` turns it off.
- A layout from the user's or the client's own library is used whenever it passes the checks (`libcheck.py`). A built-in
  layout is used only for a SWOT or a 2x2, in quadrants. On the test decks and on texts, processes, timelines, cycles,
  funnels, pyramids and Venn diagrams of 3 to 8 parts, the engine's own page was the better one every time
  (`libcheck.FORMS`). To add a kind there, first draw its layouts beside the native page and look at them.
- A built-in layout is finished like the deck's own pages (`library_finish.py`): equal parts look equal, the words grow to
  the room the shapes have.
- `testkit/deck_library_audit.py` counts the slides drawn from a layout. A native chart or table in a preset's colours is not one.
- A chart preset of the same kind styles a native chart filled with the deck's own numbers: series colours as theme
  slots, gap width and overlap (`library.style_chart`). The values, number format and labels stay the deck's.
  `MH_LIBRARY_CHARTS=0` turns it off.
- Where a layout wants an icon and the deck did not choose an icon set, a library SVG whose name matches the meaning
  is drawn as a native shape in a theme colour, alt text `icon:library:<meaning>` (P9 counts it as an icon, not a
  picture); otherwise the built-in icons. `MH_LIBRARY_ICONS=0` turns it off.
- The checks run on library slides like on every other slide. No shape name, alt text or note carries a library file,
  item or icon name.

## Licensing

The reference decks are copyrighted works of their publishers, kept for private study only. The template packs come
under their vendors' terms. Nothing from the knowledge base is committed, shipped in the installer or shown to a
user, except when the user turns on "show references" on their own machine:

- not the decks, the items or the thumbnails;
- not text, shapes or images cut from them;
- not labels that name a deck.

The repo keeps only code, tests, rules and numbers measured from it (distributions such as median, p10 and p90).
Tests in `app/tests/test_kb_hygiene.py` fail if a PPTX over 1 MB, an image under `app/engines/forge/data/`, or a deck
or image in the test fixtures is committed.

Items cut from the user's own uploaded files (group `examples_uploaded`) are left out of every result, number and
golden set unless a call asks for them.

## Get it

It lives in the private repo `hamzaziada4422/Slide-templates`, folder `kb/`, as zips split into parts under 90 MB.

```bash
git clone --depth 1 https://github.com/hamzaziada4422/Slide-templates ~/Slide-templates
```

```bash
cd ~/Slide-templates/kb && ./reassemble.sh
```

```bash
mkdir -p ~/meshpool_kb && for z in slide_engine_kb slide_engine_originals_pdfs slide_engine_templates_original; do unzip -q ~/Slide-templates/kb/$z.zip -d ~/meshpool_kb/; done
```

```bash
export MESHPOOL_KB=~/meshpool_kb/slide_engine_kb
```

`reassemble.sh` joins the parts and checks each zip against `SHA256SUMS.txt`. Put the export line in `.env.kb` at the
repo root (gitignored) to keep it. Code reads the `MESHPOOL_KB` environment variable, else the user's library in the
data folder.

## What degrades when it is missing

Nothing in a normal build. `engines.forge.kb.available()` is false, every lookup returns an empty result, and the log
says once that the knowledge base is off. The reference numbers in `app/engines/forge/data/reference_stats.json` ship
with the engine and need no knowledge base. Tests that need it are marked `needs_kb` and skip.

## What Forge adds to it

`app/engines/forge/kb.py` reads the original index and writes its own tables to
`$MESHPOOL_KB/library/labels.sqlite`; the original items table is never changed.

| Table | What |
|---|---|
| `scores` | a deterministic quality score per item, 0 to 1: tier, text to shape ratio, placeholder text, shapes off the slide, overlapping text boxes, size, colour and font counts, gradients, and whether it rendered |
| `labels` | a vision label per item: category, subcategory, one line description, quality 1 to 5, usable as is, style tags |
| `features` | an image fingerprint per thumbnail (difference hash, colour histogram, ink layout grid) for `similar` and near-duplicate removal |
| `golden` | the golden set: labelled quality 4 or 5 and usable, near duplicates removed |
| `ingested` | items added with `ingest` |

It also writes `library/golden.jsonl` and `reports/library_audit.md`.

## Commands

From `app/`, with `MESHPOOL_KB` set:

```bash
python -m engines.forge.kb search "process flow 5 steps" --limit 5
```

```bash
python -m engines.forge.kb similar ITEM_ID -k 5
```

```bash
python -m engines.forge.kb priors process_steps
```

```bash
python -m engines.forge.kb score
```

```bash
python -m engines.forge.kb labels labels.jsonl
```

```bash
python -m engines.forge.kb golden
```

```bash
python -m engines.forge.kb audit
```

The Python API is `available()`, `search(category, scope, text, tier, limit)`, `similar(item_id, k)`,
`thumbnail(item_id)` and `priors(archetype)`.

## Add new templates

```bash
python -m engines.forge.kb ingest ~/new-templates
```

For every `.pptx` or `.potx` in the folder, ingest:

1. Cuts one item per slide, plus one per large top-level group (3 or more shapes, 6% or more of the slide).
2. Drops duplicates. The key is a hash of the shape tree's structure (geometry, nesting and fills, without ids,
   names, positions or text) plus the size.
3. Makes a thumbnail. LibreOffice converts in chunks; a chunk that hangs is killed with its process group, and its
   files are retried one at a time with a short timeout.
4. Gives each item a heuristic category and a quality score.

Items land in `library/ingested/`, `thumbs/` and the `ingested` table. Vision labels can be added afterwards with the
`labels` command. Running ingest again on the same folder adds nothing.

## The layout vault and library components

- `python -m engines.forge.vault private` writes one linked note per usable library item into
  `$MESHPOOL_KB/vault/`, with its name, when to use it, its structure, its text slots and what each holds, and the
  Forge layout that draws it. The public vault of Forge's own layouts is in `docs/deck-engine/vault/`. The
  `slide_layouts` tool searches both.
- A slide with `"archetype": "library", "item": "<id>", "slots": {...}` rebuilds that item as native shapes in the
  deck's theme at render time (`engines/forge/component.py`): pictures, charts, effects and gradients are dropped,
  colours map to theme slots, template text is cleared and the writer's text goes into the slots. No item id, name
  or label is written into the deck. Without the knowledge base the slide's `fallback` is drawn instead.

## Library numbers (2026-11-20)

The vision pass labelled 2,991 items: the `consulting_grade` and `business` tiers plus all full slides, without basic
shapes of 3 nodes or fewer. Two thirds of them (2,082) scored quality 1 or 2: decorative, clip-art or
placeholder-only. 215 scored 4 or 5, and 214 of those are usable as is. They form the golden set:

| Category | Golden items |
|---|---|
| Charts | 44 |
| KPI metrics | 26 |
| Process flows | 26 |
| Matrices | 20 |
| Issue trees | 13 |
| Tables | 13 |
| Everything else | 72 |

Most golden items come from the `consulting_grade` tier (130 of 360) and the `business` tier (70 of 3,730).
