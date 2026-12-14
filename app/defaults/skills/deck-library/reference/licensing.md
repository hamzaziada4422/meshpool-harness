# Licensing

What each source may be used for. The registry stores a `license` field per asset, icon and picture.

| Source | Licence field | Use |
|---|---|---|
| Built-in library (`engines/forge/data/slide-library`) | `think-cell, meshpool only (NOTICE.md)` | drawn inside meshpool decks only, as native shapes in the deck's theme; read-only |
| House kit (`engines/office_kits/deck/house/library`) | `house kit, meshpool` | drawn in meshpool decks |
| User library (the data folder) | `user library, this user only` | this user's decks only |
| Shared library (`MH_SHARED_LIBRARY`) | the company's terms | decks of that company |
| Bundled icon sets (`engines/icons`) | each set's licence file | drawn as shapes or media in decks; the set's files stay in the app |
| Library icons | as their library | as their library |
| Pictures | per result (`license`, `credit`) | as the licence says; credit shown when it asks |

## Never

- Copy a library slide file, a template, an icon set file or a stock picture into a deliverable as a file (an
  attachment, a zip, a "source" folder). The deck gets drawn shapes, or a sized picture placed under its licence.
- Write a library file name, item id, asset id or library name into a deck: shape names, alt text, notes, file
  properties.
- Put sample text or sample numbers from a library asset on a slide.
- Write into the built-in library, or put caches or registry files in any library folder. Caches go in
  `kb.cache_dir()`.
- Reuse think-cell material outside meshpool.

## When the libraries are off

With `MH_ASSET_REGISTRY=0` and `MH_LIBRARY_PICK=0`, or when no library holds items, nothing from any library is used
and the engine draws exactly what it drew before.
