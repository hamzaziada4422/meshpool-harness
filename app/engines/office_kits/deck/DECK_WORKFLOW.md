# Deck workflow: steps to reach the acceptable level

This file sets out the steps for building any deck to the quality bar, whatever the topic. It covers both cases: a template supplied and no template. **These are only the steps used so far.** The agent can add steps, checks, tools, assets and better methods anywhere it sees fit. Nothing here is a ceiling or a budget limit. If the agent finds a better way to reach the bar, it uses it and adds it to this file.

The file names no client, firm or deck, so it can sit in the private kit or the harness.

---

## 1. The acceptable level

### The test

Put each slide's render next to the closest exemplar slide of the same type (the exemplar decks in the private kit, or the closest house slide). If it would stand out in that deck as plainer, emptier or messier, it isn't done. A reader shouldn't be able to tell which decks were built by the engine and which by a consulting team.

"Correct but plain" fails. Slides drawn from nothing with a generator, made of loose bullets on white, were rejected before. That's the floor to stay above.

### Standing rules from the user (every deck, no exceptions)

- No text in all caps, and no small-caps styling. Type everything in sentence case, even where the template's style uses caps.
- No em dashes anywhere in the deck or the reply.
- Plain, human wording. It shouldn't read like a journalist or a headline writer: simple words, no slogan phrasing, no "what the evidence tells us" framing.
- No invented numbers. Every figure comes from a source; anything missing is marked `[__]` or "Illustrative".
- The template file is the truth for colours, fonts, client name and layout. The prompt is not.
- Keep anything client-derived (templates, exemplars, their text and figures) out of public repos.

### The ten traits every exemplar shares

| # | Trait | What it means in practice |
|---|---|---|
| 1 | The title is the finding | A full sentence, one or two lines, often with the number in it. Bold lead clause, regular rest. Titles alone read as the argument. |
| 2 | A section anchor beside the title | A section number badge or a section tracker, so the reader knows where they are. |
| 3 | Panels, not floating text | Every block sits in a framed panel or under a header bar. Two or three panels per slide on a fixed grid. |
| 4 | Panel headers are icon, label, short accent bar | One icon family, a bold label, a short coloured underline. |
| 5 | Charts carry the message on the bars | Data labels on, no gridlines, actuals dark, forecasts grey, one bright highlight, a growth arrow with a pill label, a unit line under the chart title. |
| 6 | An insights box under the evidence | Three or four bullets, a bold key phrase in each, the number bolded. |
| 7 | Big numbers as objects | KPI circles or pills, the number large and the unit small beneath; score chips beside panel headers. |
| 8 | A takeaway banner and a sourced footer | One sentence above the footer; the footer holds sources, disclaimer and page number. |
| 9 | Real logos and flags, not words | Company logos on peer slides, flag chips on country slides. |
| 10 | Navigation slides | Agenda trackers with the current section highlighted, step-reveal slides, designed dividers. |

### Measurable rules (13.33 x 7.5 in canvas; scale for other sizes)

**Grid**
- Side margins 0.4 to 0.5 in. Title at a fixed top position, title rule about 1.25 in, footer rule about 6.95 in.
- Two or three panels, 0.2 to 0.3 in gutters, tops aligned, bottoms aligned or centred on purpose.
- Nothing below the footer rule except the footer, the source line and the page number.

**Type**
- Title 20 to 24 pt, bold lead, never three lines.
- Panel headers 12 to 14 pt bold. Body 10 to 12 pt on dense slides, 14 to 16 pt on sparse ones.
- Nothing below 8 pt, and 8 pt only for sources and disclaimers.
- KPI numbers 20 to 32 pt, the unit 8 to 9 pt beneath.
- Bold two to four key phrases per paragraph and every number that matters. Nothing else bold.
- Never shrink type to fit. Cut words or pick a bigger slot.

**Colour**
- Primary dark for header bars and the strongest element. One bright accent for the one thing to notice (one per chart, one or two per slide). Grey for forecasts and secondary items. Tints of the primary for panel fills.
- White text on dark fills, dark text on light fills, never grey on grey.

**Charts**
- Native and editable. New data goes in through the chart's own data (embedded workbook included), so styling stays.
- Data labels on; value axis and gridlines off when labels are on; category labels bold.
- A number format on every series. Never raw floats.
- A legend only for multi-series charts, above or below, never beside. Highlight by colour, not by legend.

**Icons**
- One family and one style per deck, in the primary colour.
- 0.3 to 0.45 in in panel headers, 0.5 to 0.7 in inside ringed circles.

**Density**
- High and structured: every block in a panel, a clear reading order (left to right, top to bottom).
- Every content slide has a visual: chart, diagram, KPI row, logo grid, table or icon cards.

### Never

- Plain bullets on a white slide with no panel or visual.
- Default chart styling (gridlines, legend on the right, Office blue).
- More than one bright highlight competing on a chart.
- Decorative stripes that carry no meaning; gradients, 3D, clip art; mixed icon styles.
- Centred body text.
- Sample text, empty slots, orphan shapes or leftover template content.

---

## 2. Pick the path

| The request comes with | Path | Starting point |
|---|---|---|
| A .pptx or .potx template | A: fill the template | The supplied file, edited in place |
| No template | B: build from the house template | `house_neutral.pptx`, rebranded if a brand is given. Never draw from nothing. |
| A slide image to reproduce | Replica | Sample colours and boxes from the image, build editable, compare renders side by side |
| A deck to recolour | Recolour | `make_house.py --rehue` or `--palette` across slides, layouts, masters, charts and single-hue pictures |

In both A and B a template slide is a set of parts, not a fixed page. Delete what the story doesn't need and bring in pieces (arrows, KPI rows, chevrons, panels, cards) from any slide or library.

---

## 3. The steps

```
Inspect → Template card → Font gate → Frame → Research → Storyboard → Design and assets → Structure → Place → Fill → Draw what's left → Pre-render checks → Render and review → Fix (two rounds) → Deliver → Learn
```

### Step 1. Inspect the inputs

1. List what was actually given. Copy uploads to a working folder; never edit the original.
2. Read the current pptx skill (`SKILL.md`) every run. Script names change; never reuse names from an old chat.
3. Read any style skill the user named.
4. Pick the path (section 2).

### Step 2. Template card (once per template, then reuse)

```bash
python3 tools/deckkit.py profile template.pptx -o template_profile.json
python3 $S/thumbnail.py template.pptx template-thumbs
python3 $S/slide_text.py template.pptx > template_text.md
python3 tools/deckkit.py idmap template.pptx --slide N -o idsN.png   # shape ids drawn on the slide
```

Then write `template_card.md` and keep it beside the template:

- Size, fonts (installed or not), theme colours, plus any hard-coded colours the slides use.
- Hidden slides; slide-number fields (never type over them).
- Text baked into masters and layouts (footer brand names, sample headings). These must be replaced or removed.
- think-cell frames, tags, comments and edit history to strip.
- One row per useful slide: functional type, what it's for, slots by shape id with role and capacity (lines x characters).
- Rules learned on this template (word limits, wording rules).

Look at the thumbnails yourself. Profiles miss things a picture shows.

### Step 3. Font gate

If the template's font isn't installed, install it (`~/.fonts`, then `fc-cache -f`) or ask the user for the files. Without it, text fit in renders is approximate: leave about 10 percent spare room in every box and say so on delivery.

### Step 4. Frame the deck

Settle five facts. Ask at most one question, only if a wrong guess wastes the deck. State the rest as assumptions in one line.

| Fact | Default |
|---|---|
| Audience and the decision they make | An executive team approving a recommendation |
| Live talk or pre-read | Pre-read, moderate density |
| Length | 8 to 12 slides |
| Brand | The template, unchanged |
| Evidence | Supplied facts first; researched facts with sources; gaps marked `[__]` |

### Step 5. Research

- Look up anything that describes the world as it is now (figures, programs, who runs what, latest results). Don't state it from memory.
- Prefer primary sources: agencies, regulators, official programs, company filings, peer-reviewed work.
- Record every fact with its source and date in a facts file grouped by slide. Each slide's source line is built from that file.
- Note where evidence is weak or preliminary, and say so on the slide rather than overstating it.
- Check that a number used on two slides has the same value on both.

### Step 6. Storyboard

1. Governing thought: one or two sentences with the recommendation.
2. Two to four sections, each one claim.
3. One row per slide: takeaway title, evidence and source, visual, archetype, source slide or piece, fits yes or no.
4. Check every title and text block against the slot capacity on the card now. A title that doesn't fit gets rewritten now, never shrunk later.
5. Read the titles alone: they must tell the argument and end on the decision and next steps.
6. Vary the layouts.
7. Show the storyboard to the user before building when the deck is over 10 slides and the user is there.

### Step 7. Design and assets

For each row, decide how the slide gets its look before building. Use the first source that fits:

| Source | When |
|---|---|
| A template slide | The template has a slide of this type |
| A whole exemplar or house slide | It matches the archetype; place it onto a title-only slide |
| A library piece | One block is missing: KPI row, chevrons, arrow, matrix, logo grid, card |
| Icons and logos | Search the icon library; get logos from the company's own site or the client as SVG or PNG |
| Drawn with native shapes | Nothing above fits. Follow the measurable rules exactly. |

```bash
python3 tools/deckkit.py search --kb house/library --kb exemplars/library --text "chevron" --limit 12 --sheet cands.jpg
python3 tools/deckkit.py icons icons.jsonl --query "growth chart"
python3 tools/deckkit.py iconpng icon.svg --color <primary> --bg FFFFFF -o icon.png
```

Open the thumbnail sheet and look before choosing. Library labels are heuristic. One source family per deck keeps shapes related. A deck built with no icon or parts library is the worst case and will look rougher. Say so on delivery.

### Step 8. Structure (before any content)

```bash
python3 -c "import sys; sys.path.insert(0,'tools'); import make_house as m; m.keep_slides('template.pptx', [1,2,7,21], 'structured.pptx')"
python3 -c "import sys; sys.path.insert(0,'tools'); import make_house as m; m.scrub('structured.pptx')"
python3 $S/add_slide.py unpacked/ slideN.xml --after slideN.xml   # for repeats, then clean.py
python3 tools/deckkit.py profile structured.pptx -o profile.json
cp structured.pptx baseline.pptx      # every check compares against this
```

- `keep_slides` keeps the listed slides in order, unhides them and drops the rest. A slide listed twice is kept once; duplicate it with `add_slide.py`.
- `scrub` removes think-cell frames, tags, comments, edit history, the slide-title list and unused media.
- Replace text baked into masters and layouts (footer brand names) now. If the new text is longer, widen its box from the anchored edge so it doesn't run into the page number.
- Never copy a slide file by hand. Never duplicate after editing content. Zip from inside the folder after deleting the old output.

### Step 9. Place pieces

```bash
python3 tools/deckkit.py place structured.pptx piece.pptx --slide 4 --x 8.4 --y 4.6 --w 0.6 --h 0.7 -o structured.pptx
python3 tools/deckkit.py addimage structured.pptx icon.png --slide 4 --x 1 --y 1 --w 0.4 -o structured.pptx
python3 tools/deckkit.py profile structured.pptx -o profile.json
```

Keep pieces on the slide's own grid: same left edges, gutters and baselines. Pass `--palette` for pieces with hard-coded colours. Remove stray bullets on placed badges.

### Step 10. Fill by shape id

Write `spec.json` from the storyboard and fill:

```bash
python3 tools/deckkit.py fill structured.pptx spec.json -o out.pptx
```

- Text goes inside existing runs so template formatting stays. Never set `text_frame.text` directly.
- Every sample box gets real text or is deleted. Stay within about 20 percent of the sample length.
- Titles: bold first run holds the finding, regular second run the implication.
- Logo and flag slots: real images, names or deleted.
- Charts: new data through `fill` (`replace_data`). Free fixed axis bounds when new data exceeds them. Set `point_colors` and `label_format`.
- Delete whole unused groups, not just their text.
- Footers: source line, notes, pills. Fill or delete each one.

### Step 11. Draw what's left

Only for visuals nothing else covers (custom diagrams, cycles, scenes).

- Use the template's palette only, hard-coded from the card.
- Set an explicit colour on every new text run. New runs can inherit white or other colours from the template and vanish.
- Labels never sit on arrows or lines. Lay out arrows and labels as pairs, with clear space between.
- Group each drawn scene so a user can move it in one piece. Add alt text.
- If you replace a template icon with a drawn one, match its size and position and keep one icon style.
- XML rules when editing directly: lxml or `defusedxml` only, escape `&`, shapes close with `</p:txBody>` and table cells with `</a:txBody>`, never reuse a stale string index, one `<a:p>` per item with bullets from the layout, never a typed bullet character. If a slide breaks, restore it from the pristine template.

### Step 12. Pre-render checks

```bash
python3 tools/deckkit.py fitcheck out.pptx --baseline baseline.pptx
python3 tools/deckkit.py leftovers baseline.pptx out.pptx
python3 tools/deckkit.py integrity baseline.pptx out.pptx
python3 tools/deckkit.py numbers out.pptx
python3 tools/deckkit.py overlaps out.pptx --baseline baseline.pptx
python3 $S/office/validate.py out.pptx --original baseline.pptx
```

Then scan every XML part for leftover template words (the client name, its products, sample headings, old footer text) and for all-caps text and em dashes:

```bash
mkdir -p x && cd x && unzip -qo ../out.pptx && grep -rioE "<old brand>|<old client>|lorem|xxxx|click to add" --include=*.xml .
```

Fix every overflow flag by cutting words or using a bigger slot. `integrity` must pass unless the task was to change the template itself.

### Step 13. Render and review

```bash
python3 $S/office/soffice.py --headless --convert-to pdf out.pptx
rm -f slide-*.png && pdftoppm -r 110 -png out.pdf slide
```

Look at every slide, then at contact sheets of four. Check against this rubric, slide by slide:

1. Does the title state the takeaway and fit on its lines?
2. Is every number in the facts file, with the same value everywhere?
3. Any text cut off, overlapping, touching an edge, or sitting on a line, arrow or footer rule?
4. Any sample text, empty slot, orphan shape, invisible text or leftover template item?
5. Same title position, fonts and chart label style as other slides of its type?
6. Any all-caps text, em dash or headline-style wording?
7. Beside the closest exemplar slide, does it look plainer, emptier or messier? Name what's missing: panels, icons, KPI objects, chart labels, banner, sources.

Then the whole deck: do the titles alone tell the argument, and does it end with the decision and next steps?

For high-stakes decks, hand the renders, storyboard, facts file and rubric to a separate reviewer that never saw the build.

### Step 14. Fix, at most two rounds per issue set

Fix what the checks and the review found, re-run step 12, re-render the changed slides. After two rounds, deliver and list what's still open rather than looping. The agent can run more rounds when it sees real gains.

### Step 15. Deliver

- Send the .pptx and the slide renders.
- Reply briefly: what the deck argues, the slide list in one line each, and the gaps (approximate fonts, shape icons in place of library icons, approximate figures, preliminary evidence, footer or master text changed).
- Sources listed.
- One next step if there's a real one.

### Step 16. Learn

- Update the template card with every new rule or trap found.
- Add new failure modes to section 5 of this file.
- Save the run log (section 6) next to the deck.

---

## 4. Command reference

| Command | Purpose |
|---|---|
| `deckkit profile` | Slot map: every shape, id, box, font size, capacity |
| `deckkit idmap` | Render a slide with every shape id drawn on it |
| `deckkit fill` | Write text, tables and chart data by shape id, keeping formatting |
| `deckkit fitcheck --baseline` | Predict overflow and sideways growth before rendering |
| `deckkit leftovers` | Sample text, placeholders and logo slots still in the deck |
| `deckkit integrity` | Masters, layouts and theme unchanged from the baseline |
| `deckkit numbers` | Every number by slide; raw floats and unformatted chart labels |
| `deckkit overlaps --baseline` | New collisions and shapes off the slide |
| `deckkit search --sheet` | Find library slides and pieces, with a thumbnail sheet |
| `deckkit place` | Drop a library piece into a box |
| `deckkit icons`, `iconpng`, `addimage` | Find, recolour and place icons, logos and pictures |
| `make_house.keep_slides` | Keep and order slides |
| `make_house.scrub` | Strip think-cell, tags, comments, history, unused media |
| `make_house.py --neutralize --prune-layouts --rehue --swap` | Build or rebrand a house template |
| `add_slide.py`, `clean.py`, `validate.py`, `soffice.py`, `thumbnail.py`, `slide_text.py` | The pptx skill's scripts (check names in the current `SKILL.md`) |

`$S` is the pptx skill's scripts folder. `tools/` is the deck kit's tools folder.

---

## 5. Failure modes seen so far, and their fix

| Failure | Effect | Fix |
|---|---|---|
| Drawing a deck from nothing, or on top of a template | Plain slides, wrong masters, brand drift | Fill the template or the house file |
| Trusting the prompt over the file | Wrong palette or client name | The file is the truth |
| Editing content before duplicating slides | Copies carry the edited text | Structure first |
| Duplicated slide shares its chart | Editing one chart changes both | `fill` copies the chart part first |
| String replace on near-identical sample text | Wrong shape edited | Fill by shape id |
| `text_frame.text = ...` | Formatting collapses | Write inside runs |
| New runs without an explicit colour | Text renders invisible (inherits white) | Set colour on every new run |
| Missing bold on an explicit run inherits bold | Whole line bold | Missing bold means off |
| Spacer paragraphs swallowed by fill | Bullets lose their spacing | Keep spacer paragraphs between items |
| Typing over a slide-number field | Doubled page number | Skip fields |
| Text baked into masters and layouts | Old brand on every slide | Replace in masters and layouts during structure |
| Longer footer text in an auto-sized box | Runs into the page number | Widen from the anchored edge |
| Source line placed on the footer rule | Looks struck through | Place it below the rule, like the template's own |
| Chart legend or labels with no set colour | Invisible legend text | Set legend and label colours |
| Fixed chart axis bounds | New data clipped | Free max and min when data exceeds them |
| Label format set only at plot level | Raw floats on some labels | Set it on every data-label level |
| Labels placed on arrows or rain lines | Unreadable labels | Lay out arrows and labels as pairs with clear space |
| Template icons deleted and replaced by rough shapes | Weak summary slide | Use the icon library; flag it if none is available |
| think-cell frames, tags, comments left in | Client data travels with the file | `scrub` |
| Emptying a slot instead of deleting it | Empty frames on the slide | Delete the whole group |
| Deleted animated shape with timing kept | Repair prompt in PowerPoint | Drop `<p:timing>` |
| Hidden template slides kept | Old content delivered | Card lists them; storyboard decides |
| Rendering without the template font | False fit or false overflow | Font gate |
| Numbers that disagree across slides | Credibility loss | Facts file, `numbers`, rubric item 2 |
| Zipping over an old file | Deleted parts survive | Delete first, zip from inside |
| A designed spill flagged as overflow | False alarms | `fitcheck --baseline` |
| Group children mapped to wrong boxes | Wrong ids in `idmap` | Apply group transforms (`abs_box`) |
| Small caps in title styles | Caps on screen | Strip `cap` attributes |
| Endless fix loops | Time lost | Two rounds, then deliver with open items |

---

## 6. Run log to keep for every deck

Record this next to each deck so the next run starts from it:

1. Inputs: prompt, template, sources, tools available and not available.
2. Template card findings: size, fonts, colours, baked-in text, slides used and their shape ids.
3. Facts file with sources.
4. Storyboard with archetype and source per slide.
5. Build steps in order.
6. Each check and render round: what ran, what it found, what was fixed.
7. Final checks passed, and the leftover scan result.
8. Open gaps at delivery.

---

## 7. Done means

- Every slide passes the exemplar side-by-side test.
- All step 12 checks pass; validation passes against the baseline.
- No leftover template text, all-caps text, em dashes, invisible text, overlaps or overflow.
- Every number is sourced and consistent; every data slide has a source line.
- Titles alone tell the argument.
- The reply lists the gaps honestly.

---

## 8. Open for the agent to add

This list is a starting point, not a limit:

- Better icon and parts search (by meaning, not only labels).
- A check that flags labels sitting on lines or arrows before rendering.
- A check for text runs with no resolvable colour.
- An automatic exemplar side-by-side scorer.
- Auto-grouping and alt text for drawn scenes.
- Speaker notes from the storyboard.
- Any step, tool or rule the agent finds that gets decks to the bar faster or more reliably.
