# Deck kit: consulting-grade decks, with or without a template

Process, design standard, tested tools and a client-free house template for building decks that look like a top consulting firm's work.

- **Path A, a template is supplied:** fill the client's or firm's template by shape id, keeping its masters, fonts and colors (`PLAYBOOK.md`).
- **Path B, no template:** build from `house/house_neutral.pptx`, rebranded to the requested color and logo, then fill it the same way (`PATH_B_NO_TEMPLATE.md`).

In both paths a slide is a set of parts, not a fixed page: `house/library` holds every house slide cut into 297 reusable pieces that `deckkit place` drops onto any slide.

## Start here

| If you are | Read |
| --- | --- |
| An agent | `AGENT_BRIEF.md`, then run `bash tools/selftest.sh` |
| A reviewer | `PLAYBOOK.md` Part 0 and Part 1, `house/house_neutral_sheet.png`, `DESIGN_STANDARD.md` |

## Contents

| Path | What it is |
| --- | --- |
| `AGENT_BRIEF.md` | Instructions for an agent session |
| `PLAYBOOK.md` | Part 0 picks the path. The process: inspect, template card, frame, storyboard, design and assets, structure, place and fill, checks, render and review, deliver. Lessons, research, failure modes, run log |
| `PATH_B_NO_TEMPLATE.md` | The no-template path: rebrand the house file, storyboard on its archetypes, structure, place pieces, fill, check, compare. Making another house file |
| `DESIGN_STANDARD.md` | What good looks like: ten traits, slide archetypes, measurable rules for grid, type, color, charts and icons, defects to avoid |
| `LIBRARY_GUIDE.md` | The house parts library, other slide libraries, icons |
| `house/` | `house_neutral.pptx`, its contact sheet, `HOUSE_CARD.md` (archetypes, slot ids, rebrand recipe), `library/` (297 pieces with thumbnails and a search index), `assets/` |
| `tools/deckkit.py` | `profile`, `fill`, `fitcheck`, `leftovers`, `integrity`, `overlaps`, `numbers`, `search`, `place`, `icons`, `iconpng`, `addimage`, `idmap` |
| `tools/make_house.py` | Builds a house template from any editable deck: keeps chosen slides, removes client text, figures, logos, flags, think-cell data, comments and history, prunes unused layouts, rehues and swaps logos |
| `tools/enrich_house_index.py`, `tools/build_exemplar_index.py` | Give library pieces categories and search words; build the search index |
| `tools/selftest.sh` | Runs every tool end to end on a stand-in template (Path A) and on the house template (Path B) |
| `templates/` | Blank template card, storyboard form, review rubric, example fill spec |
| `tests/` | Stand-in template builder and the fill specs the self-test uses (`house_spec.json` is the Path B worked example) |
| `third_party/pptx/` | The pptx skill's scripts (add_slide, clean, validate, soffice, thumbnail, slide_text), Apache License 2.0 |

## Requirements

Python 3 with `python-pptx`, `lxml`, `Pillow`, `numpy`; LibreOffice (`soffice`, or set `SOFFICE`); `pdftoppm`; `fc-match`; `rsvg-convert` for SVG icons. The house template uses Segoe UI: install it, or treat text fit in renders as approximate.
