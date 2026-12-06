# Slide library report

How often the built-in slide library reaches a slide, before and after the December 2026 library work. Measured
with no model calls: `testkit/library_winrate.py` runs the planner's library step on the 12 frozen briefs
(112 slides) and 200 structural slides written by code, and `testkit/forge_kb_eval.py` renders and validates the
frozen briefs. Raw numbers are in `docs/deck-engine/library-metrics/`.

## What changed the numbers

- The quality gate is stricter. `libcheck.compare` now also counts the deck's density caps (P10: body words,
  bullets and bullet levels for the slide's archetype). A library slide may not break one that the native slide
  keeps. On main, all 20 library matrices and 3 library processes broke P10 in the deck. They now keep the native
  slide. The column "main, new gate" measures main with only this check added, so the two last columns compare like
  with like.
- Layouts whose words sit inside groups can now be read and drawn (`component._ungroup`).
- New kinds: text blocks side by side (2 to 4 text parts), a grid's dated roadmap part, and agendas from vertical
  text lists.
- Up to six layouts are measured per slide (was three). Each still has to pass every check.
- Two layouts that were tried at least 10 times and never won are in `library_pick.DENY`.

## Per kind

Pick rate is slides drawn from the library out of the slides of that kind. Win rate is slides drawn from the library
out of the slides where at least one layout was measured.

| Kind | Slides | Main: picked / tried | Main, new gate: picked / tried | After: picked / tried |
|---|---|---|---|---|
| text blocks | 18 | not a kind | not a kind | 6 / 18 |
| process | 24 | 6 / 17 | 3 / 17 | 3 / 17 |
| cycle | 18 | 3 / 9 | 3 / 9 | 3 / 9 |
| matrix | 20 | 20 / 20 | 0 / 20 | 0 / 20 |
| timeline | 48 (24 on main) | 0 / 4 | 0 / 4 | 0 / 0 |
| pyramid | 18 | 0 / 9 | 0 / 9 | 0 / 9 |
| funnel | 18 | 0 / 3 | 0 / 3 | 0 / 3 |
| agenda | 18 | 0 / 6 | 0 / 6 | 0 / 6 |
| venn | 12 | 0 / 0 | 0 / 0 | 0 / 0 |
| table | 21 | not a kind | not a kind | not a kind |
| total | 312 | 29 / 68, win rate 43% | 6 / 68, win rate 9% | 12 / 82, win rate 15% |

Top reasons a layout lost, after: marks in a tint too pale to see, text set larger than the deck's scale, gray
template decoration, the new density check, and more empty space than the native slide. The frozen briefs drew no
slide from the library before or after: 15 of their slides now have a kind, but no layout holds their item counts
and texts.

The 24 extra timeline slides are grid roadmap parts, newly read as timelines. The only layout that fitted them
(a timeline-tagged funnel) never won in 11 tries and is now denied.

## Deck rules (forge_kb_eval, 12 frozen briefs)

| Rule | Before | After |
|---|---|---|
| P13 | 55 | 55 |
| P20 | 29 | 29 |
| P14 | 8 | 8 |
| P10 | 6 | 6 |
| P24 | 4 | 4 |
| P26 | 4 | 4 |
| P1 | 3 | 3 |
| P15 | 3 | 3 |
| P11 | 1 | 1 |
| P34 | 1 | 1 |
| total | 114 | 114 |

Failed deck rules did not increase.

## Layouts

| | Before | After |
|---|---|---|
| Layouts in the library | 489 | 489 (275 labelled usable) |
| Layouts in a picker kind's categories | 152 | 217 |
| Of those, readable for a kind (a series of units, no picture) | 62 | 132 |
| Labels, features, golden set | 0, 0, 0 | 489, 489, 63 |

The 498 rejected per-slide files are all accounted for: 497 are slides of decks the library already holds, and 1 is
not a slide file. None needs its original deck.

## Icons (300 common slide meanings, `testkit/icon_hitrate.py`)

| | Before | After |
|---|---|---|
| Library icon found | 11% | 50% |
| Set icon found | 91% | 91% |
| Either | 91% | 92% |

## Charts

13 of 24 chart kinds take a library style (was 8 counting the kinds that reached a style through another kind). The
other 11 are native only, by design: pie, doughnut and scatter colour each slice or point by meaning. The mapping is
`STYLE_BORROW` in `engines/forge/library.py`.

## What a slimmer asset could drop

| Items | Count | Size |
|---|---|---|
| Layouts labelled unusable (pictures, or no text the picker can read) | 214 | 23.4 MB |
| PNG and EMF icons that are not drawn | 164 | 0.7 MB |
| Denied layouts | 2 | 0.1 MB |

Dropping all three would take the library from 53 MB to about 29 MB. Nothing is deleted: what ships is the owner's
call (see `OWNER_ACTIONS.md`).
