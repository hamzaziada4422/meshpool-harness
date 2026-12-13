# Deck library: decisions

Decisions taken while working on my own, with the reason for each.

## Registry and ids
- **Hash.** content_id is BLAKE3 when the `blake3` package is installed, else BLAKE2b-256. The algorithm is stored in the registry's meta table, so a registry built with one is never read as the other.
- **Optional packages.** blake3, msgpack and sqlite-vec are optional. Without them the registry uses BLAKE2b, JSON and a numpy cosine. No new required dependency.
- **Near duplicate threshold.** A perceptual hash (dhash, 64 bit) Hamming distance of 6 or less marks a near duplicate (PHASH_DUP = 6). On the built-in library this joins template copies that differ only in sample text or a colour, and keeps layouts with a different count apart. Recorded in registry.py.
- **Semantic step.** SigLIP 2 is not available here (no torch, no weights, and adding them breaks the no-new-assets rule). Step 5 uses a hashed bag-of-words text vector (512 dimensions) over titles, labels and categories, plus the library's own perceptual features. See the blockers file.
- **Where it lives.** The registry, its blobs, the lookup file and thumbnails are in `kb.cache_dir()/registry`. The built-in library is only read.
- **Signature.** `job|count|density|visual|data|scope|slots|aspect`. The first six fields are the legacy key, so a prefix match is the old exact match.
- **Speed.** Lookup steps 1 to 5 run from an in-memory map that is loaded once and reloaded when the lookup file changes. p95 is 8.9 ms on 2,000 lookups (target 50 ms).

## Anchor detection
- **Charts are chart styles.** A chart drawn as shapes (think-cell style) gets one chart anchor. Its ticks, data labels and legend entries are part of the drawing, not anchors, series, parts or units.
- **Rings.** Same-size text slots placed on a circle around one centre form the main series of a cycle, venn, petal or wheel, ordered clockwise from the top, when they outnumber any row or column inside it.
- **Parts must be whole.** A part needs words and drawing, at least 12% of the asset's area, no big shape of the rest cut by its box, and more than short one-line labels.
- **Units must be repeated elements.** A unit holds words and covers between 0.4% and 45% of the asset. If fewer than half the units pass, or units overlap each other by more than half, the asset has no units.
- **Pictures.** A text placeholder that only says image, picture, photo or logo is a picture anchor.

## Adaptation
- **Clone keys.** A re-counted unit's copied shapes get the key k + 100000 x j. The schema check accepts those keys on a slide that carries `adapt`.
- **Re-spacing.** A layout whose aspect differs from its box by more than 15% is re-spaced along its main axis, never stretched more than 1.8 times.
- **Order.** The registry picker tries whole, then whole re-counted, then a part scaled (and re-counted). The first step with a fitting candidate wins. The item search of library_pick stays as the fallback, and with the registry off (`MH_ASSET_REGISTRY=0`) or no library the output is exactly what it was.

## Pictures and icons
- **Config.** Picture models, prices, the deck cap (1 USD) and the per-image cap (1 USD) are in the `pictures:` section of `engines/forge/rules.yaml`. Prices are estimates until checked against the gateway.
- **Stock.** Pexels, then Unsplash, only with `PEXELS_API_KEY` or `UNSPLASH_ACCESS_KEY` set.

## Release 0.0.34 (I own the release)
- **Content.** 0.0.34 is the candidate 377db2d (deck 0c931cb8, DCF 49193245, scan-workers test fix), plus 3172da0 (the cycle ring badges clear of the arrows), cdff702 (the label collision gate), the cut-off check fix, and the deck-library work in this file. The user asked for the deck library in 0.0.34.
- **The registry ships; the picker fallback is opt-in.** In 0.0.34 the shape index search (`library_pick._choose_index`) runs as before, with its RTL, diagram, look and figures rules. The registry's lookup order (exact, re-counted, part) runs after it only with `MH_ASSET_REGISTRY_PICK=1`. Measured on the 20 frozen briefs (157 content slides) with the fallback on: one slide changed (deck 13) and that deck gained a failed rule (P15, archetype repeat) and one more P13 finding; nothing else changed, because the slides the search leaves are grids with a look the writer chose, cycles and pyramids (native by 0.0.34's rules) or charts, and libcheck rejected the other registry picks. One regression for no gain, so it is off by default. Anchor detection is also below its 90% gate (BLOCKERS). The registry, icons, picture cascade and the skill ship and are used by the skill's scripts. `MH_ASSET_REGISTRY=0` turns the registry off. The 90% library-share target is not met.
- **First build in the background.** A cold build of the built-in library takes about 75 seconds here (2,023 assets, 46,021 icons). The first deck that needs it starts the build on a background thread and is drawn without it; later decks use it. The skill's scripts and the benchmark build in the foreground. `MH_ASSET_REGISTRY_SYNC=1` builds in the foreground everywhere.
- **The water deck's slide 3.** Two overlaps were reported for it: log-axis ticks running together (the code-deck render of 9 Dec) and the cycle arrow through badge 1 (P37, the forge render). Both are fixed in code: the label collision gate and 3172da0. The forge render of the 0.0.34 fixture shows no P37 and no layout finding.
- **P9 and P10 on that slide.** 8 icons (5 ring steps and 3 cards) against 4, and 105 body words against 100. Both were there before the fix and the space gate test does not gate them. In a live build the validator sends them back for revision. Not a release blocker.
- **DCF debt repayment schedule.** Not in 0.0.34: it was not ready when the candidate was cut. It goes in 0.0.35.
- **Branch.** Releases are dispatched from `claude/pensive-tesla-ba6o6n`, as 0.0.31 to 0.0.33 were. `main` is not changed.
- **Open look (user, 13 Dec).** The user prefers white space to grey boxes and does not want shadows on arrows or lines, or numbers beside icons. In 0.0.34: cards, callouts, row bands and side panels keep their geometry but draw no fill or border (render._open_boxes, parts.OPEN_CARDS: the band heading becomes dark type over a rule, card padding 0 so content sits on the grid); every connector, line and arrow shape loses its effects (render._no_line_shadows); a cycle whose nodes carry icons has no number badges and unnumbered step titles, and challenge-matrix rows with icons drop their numerals. Swapping the default look to "editorial" was tried first and rejected: it changes part choices and sizes and added P20, P5 and P9 findings on the live water deck; the open drawing of the same layout adds none.
- **Cover sections list.** A long section title overflowed its row into the next (P37 on the live water deck's cover). Each title is measured; the size steps down from 16 to 12 pt, then rows share the span by need.
