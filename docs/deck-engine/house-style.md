# House style

The rules every Forge deck follows, taken from two consulting deck skills (a BCG-style design system and a
McKinsey-style clarity method) and built into the engine. A rule lives in one of three places: the writer's prompt
(the model is told), the renderer (the layout makes it true), or a validator (the deck fails until it holds).

## Storyline

| Rule | Where |
|---|---|
| Answer first: the governing thought on slide 2, then 2-4 sections, each one claim its slides prove | storyline prompt (`build.VISUALS`, `STORY`) |
| The titles, read in order, tell the whole story | prompt (`build.CONSULTING`); P12 checks titles do not repeat |
| One message per slide; a title that needs "and" is two slides | prompt |
| The last slide is the decision and next steps, each with an owner and a date | prompt; closing archetype; fill check |
| The brief's slide count is the count; "no cover" means no cover | build (`narrative_n`, `no_cover`); P16 |

## Titles

| Rule | Where |
|---|---|
| A full-sentence takeaway, not a topic label | prompt; P11 (a verb) |
| 15 words or fewer, two lines at most, no full stop, sentence case, no em dashes | prompt; P11 (15 words, two lines) |
| The number in the title when the point is a number | prompt |

## Visuals

| Rule | Where |
|---|---|
| Every slide has an exhibit; a slide of bullets is a failed slide | prompt; two to four headed blocks of words are drawn as pillars, full-height cards with an icon badge (`parts.draw_pillars`, 0.0.41, `MH_PILLARS=0` off); any other words-only grid becomes an argument with a visual per block (`parts.words_only_to_argument`) |
| Two to four small charts on one slide (an exhibit set, a 2x2 dashboard): one chart style, plots on one line, one so-what across the page under them | parts `a_grid` (`_peer`, `_align_heads`, `_so_what_bar`); vizgraph form `chart_quad` |
| A chart page carries its insight: with "insights" (2-4 findings) and "metrics" (2-3 figures) the charts are condensed on the left (one a little over half, two or three stacked, four as a 2x2) and a panel on the right holds the figures, the takeaway and the numbered insights; a stats column beside the chart becomes the panel's figures; each insight sits beside its own icon badge (numbered when icons are off or no icon fits) | parts `_insights_page`, `_insight_panel`, `_insight_icons` (0.0.41, `MH_INSIGHT_PANEL=0`, `MH_INSIGHT_ICONS=0` off); writer schema (`insights` with `icon`, `metrics`) |
| A bridge whose steps are small against its totals starts its axis above zero, at a round number, with white break marks on the totals | `render._bridge_floor`, `_wf_connectors` (0.0.41, `MH_BRIDGE_ZOOM=0` off) |
| A stacked series is labelled whole (up to two points smaller), and in a row of peers its legend goes on top so the baselines meet | `chartforms` stacked labels, `legend_pos="top"` from `parts.p_chart` |
| Pillar and step cards carry their sizing figure large under the heading, in one band across the row; steps also carry their period and 2-3 actions | `parts.draw_pillars`, `pillar_units`, `step_units` |
| Icons are filled badges in the accent (a disc, the symbol in white), on by default; "no icons" in the user's words turns them off | `render.draw_icon`, `auto_icons.wanted`; `MH_ICON_STYLE=line` for outline icons |
| A short process across the page is numbered step cards the full height, an arrow between them | `parts.steps_as_cards`, `draw_pillars(steps=True)` |
| The visual follows the message: ranking -> bar, trend -> column or line, sequence -> process, plan -> roadmap, parallel items -> equal cards, results -> big numbers | storyline prompt (`VISUALS`); `story_variety` |
| Never the same visual on two slides in a row, and never the same look | `story_variety`; the renderer plans forms across the deck (`render.plan_forms`: rows next to a table become icon columns or a numbered process, chart runs alternate a side column and a row of cards, chart grids mirror); validator P15 `same_look` |
| A big number is shown once | `build.variety_checks` |
| Say each fact once: a line that repeats an earlier slide, or another line on its own slide (a callout restating the cards), goes back to the writer; the executive summary is exempt | `build.repeat_checks`; prompt |
| The insight is on the chart (think-cell): the multiple or gap as an arrow with a pill label (`delta`), the goal as a dashed target line, a short descriptor under each category; a short column chart without one goes back to the writer | renderer `_annotate_columns`; `build.fill_checks` |
| The BCG panel grammar: from-to rows (a label tile, the old way and its cost, a chevron, the new way and its cost) and evidence lists (logo and name, one line of proof); panel headings read as one argument left to right | parts `shift` and `evidence`; prompt |
| A minus is a minus sign; at most two highlighted phrases per paragraph | renderer `_rich` |
| One emphasised element per exhibit, the rest muted; values labelled directly | prompt; chart renderer (`highlight_categories`) |
| Points are drawn as cards with an icon by meaning and a 2-4 word header; four short points make a 2x2 | renderer (`render.draw_points`) |
| Zero pictures: icons and logos are native shapes | renderer; P9 |

## Composition and spacing

| Rule | Where |
|---|---|
| One exhibit across the page with its so-what under it is the norm; an argument beside it only when it has 3-4 points | prompt; table slides run full width (`render.SPLIT_TABLES` off) |
| Blocks side by side share their top and bottom edges | renderer (grid parts share one height; side columns end at the exhibit's foot); validator P20 `unaligned_feet` |
| No block of white in the body | renderer (rows of next steps and risk tables spread to the foot on alternate light bands; timelines with room get a card per milestone); validator P20 `dead_space` and `thin` |
| One grid, one margin, one footer on every content slide | template and renderer; P7, P8 |
| One title position on every content slide; blocks stack at one rhythm from the top, boxes hug their text, parallel parts share one type size, commentary never outweighs its exhibit (the full spec: [spacing.md](spacing.md)) | renderer; `spacing.audit` S1-S7 |
| A white top: the section number in the accent colour top right, an accent rule under the title, Segoe UI | renderer `_header` (the dark band only with `frame: band`, which a company master with its own title band sets: `brand.master_band`) |
| A company master is used as it is when its artwork leaves the title, body and source line clear; a word mark top right, a title band and footer text bottom left are kept (titles keep clear, go white in the band, the source line starts after the footer) | `brand._decoration`, `render.master_marks`; tested on eight masters by `testkit/template_matrix.py` |
| Never an eyebrow: no small label over a title | renderer `_header`; `test_never_an_eyebrow_over_the_title` |
| Tables: words left, numbers right, the recommended row in accent text between accent rules, no fill; a cell that only says the sources are silent reads n/a | renderer `_table`, `_cell` |
| Charts: one accent bar, the context in light grey, slim bars | renderer `_chart` |
| Columns of points share bands: leads, then detail from one line, then owner and timing on one bottom line | `compose._columns` |
| Body text 14 pt (balanced density), 12 pt at least in cards and 13 pt in the executive summary; detail moves to the notes before type shrinks | `density.SCALES`, `render.draw_points`; P5 |
| Rows and cards that stand for things carry an icon by meaning (or numbers for the whole slide) | `compose.meaning_icon`; executive summary, cards, risk columns |
| Every data slide has a source line; every number traces to a fact | renderer; P13 |

When the content is too thin to fill a slide (a roadmap of four one-line milestones), the renderer does not pad it:
the slide fails P20 and the writer is asked for the missing substance (`build.fill_checks`).

## Consulting grammar (0.0.42, the default)

The grammar of a strategy-consulting exhibit, taken from the reference decks the owner gave as the bar for every
deck. Only the layout grammar and density are taken: colours, fonts and marks are the deck's own (meshpool's theme
or the company's template), never another firm's. `MH_HOUSE_STYLE=classic`, or `render(...,
house_style="classic")` for one deck, draws the 0.0.41 look instead (`engines/forge/house.py`).

| Rule | Where |
|---|---|
| Titles read "Topic \| message": a 1-4 word topic in the accent colour, then the message; the topic is dropped when it would force the title to be cut | slide `"topic"`; `house.with_topic`, `render._header` |
| Panel headings in the accent colour over a hairline, with a short accent mark under the words | `parts._frame`, `_heading_rule` |
| The takeaway across the foot is an outlined banner, its lead clause in the accent colour | `parts._banner` (`_so_what_bar`, `p_callout`) |
| The closing column of an argument (`"conclusion": true`, or the stats beside text and process columns) sits on a light tint | `parts.conclusion_index`, `_tint` |
| A case example is three columns: Context, Actions taken, Impact (tinted) | `parts.case_columns`; writer prompt |
| A slide's `"impacts"` (2-4 figure and text pairs) are a strip under the exhibits | `parts.impact_items`, `draw_impacts` |
| Harvey matrices are light cells per row with the label inside, and a Strong / Partial / Weak key | `parts.p_harvey` |
| The executive summary is numbered cells with the evidence beside them, no chevrons | `render.a_executive_summary` |
| Stacked columns of years carry each segment's CAGR beside the last stack (`"segment_cagr"`), a row of figures under the axis (`"rows"`), and "120 (28%)" segment labels (`"shares"`) | `chartforms.segment_cagr`, `figure_rows`, `_series_labels` |
| Tables fill their region (rows up to about a third taller) | `render._table` |
| Two to four columns with short labelled headings carry one badge each by meaning (Context, Actions taken, Impact), all or none | `parts.heading_icon`, `head_icons`, `_head_badge` |
| The takeaway banner carries a flag for a decision or a lightbulb for an insight | `parts._banner` |

## Decks on the office-kit routes

Two routes sit beside forge's renderer (`engines/office_kits`, tools `deck_*`, skills `deck-template-fill` and `deck-house-template`):

- **A .pptx or .potx template is supplied (Path A).** The template is the source of truth for colours, fonts and layout; its slides are structured (`deck_structure`), filled by shape id (`deck_fill`) and checked (`deck_check`). Its theme, masters and layouts stay byte-identical, and none of its sample content survives.
- **No template, a consulting or executive deck (Path B).** The neutral house template (`deck/house/house_neutral.pptx`, 19 archetypes) is rebranded with `house_template` (`rehue`, logo) and filled the same way.

Where this route and forge disagree the stricter rule wins (see `docs/finance-engine/STANDARD.md` section 5): text is cut, never set below the template's size; every deck passes the kit's checks and `check_deck` and the deck gates; fit is measured with Selawik for Segoe UI.
