# Template deck playbook: building a polished deck from a corporate .pptx template

Version 4, 9 December 2026. Written for any agent that builds decks from a supplied template, or from the house template when there is none. Read with `DESIGN_STANDARD.md` (what good looks like) and `LIBRARY_GUIDE.md` (slides, components, icons).

## Part 0. Two paths

| The request comes with | Path | Read |
| --- | --- | --- |
| A .pptx template (a client's or a firm's) | **A: fill the template** | This file, Part 4 |
| No template | **B: build from the house template** | `PATH_B_NO_TEMPLATE.md`, then this file's Phases 4 to 8 |

Both paths end in the same place: a deck filled by shape id from a spec, checked by the same tools, rendered and compared with the exemplars. Path B never draws a deck from nothing: it starts from `house/house_neutral.pptx`, rebranded to the requested color and logo. The house file was cut from a consulting-grade deck with every client word, figure, logo and data trace removed.

In both paths a template slide is a set of parts, not a fixed page. Delete what the story doesn't need, and bring in pieces from other slides: `house/library` holds every house slide cut into 297 pieces (KPI rows, panels, chevron flows, matrices, single arrows and cards), searchable and placeable on any slide (`LIBRARY_GUIDE.md`).

## How to use this file

- **If you are an agent:** run `tools/selftest.sh` first, read this file, `DESIGN_STANDARD.md` and `LIBRARY_GUIDE.md`, then follow Part 4 step by step. `AGENT_BRIEF.md` is the short version. `tools/deckkit.py` is tested code; use it as written.

---

## Part 1. Verdict: is the first version the best way?

The core of version 1 is right: edit the supplied template, never regenerate it. Published research and your own past decks agree on that. As written, though, version 1 left five gaps, and each one cost QA rounds in past decks:

| # | Gap in version 1 | What it cost in past decks | Fix |
| --- | --- | --- | --- |
| 1 | The template is re-read from scratch for every deck | A series of process decks only became repeatable once a handoff file listed the template's constants (slide list, rId map, colors, word limits) | A **template card** built once per template and reused (Phase 1) |
| 2 | Content goes in by hand-editing raw slide XML | String replaces broke on near-identical text across cloned slides; stale string indexes and raw `&` corrupted slides | Fill by **shape id from a JSON spec**, with python-pptx, keeping each run's formatting (Phase 5) |
| 3 | Text fit is only found after rendering | A from-scratch deck needed fixes for title wrapping, overlaps and legend overflow; slide replicas needed font downsizing | **Fit check before rendering**, measured with real font metrics against each box (Phase 6) |
| 4 | The render is trusted even when the template's font is missing | Templates set in Segoe UI render with Inter in a sandbox without it, a font with different widths | **Font gate**: install the template's fonts or treat text fit as approximate (Phase 1) |
| 5 | QA is a generic checklist read by the author | A deck review found numbers that disagreed across slides, hidden old slides and a misplaced back cover | **Automated checks** (leftover text, template integrity, numbers by slide, overlaps against a baseline) plus a **fresh reviewer with a deck-specific rubric** (Phases 5 and 6) |
| 6 | "Polished" was never defined, so the bar was whatever the template's sample slides showed | Plain slides that are correct but look nothing like the exemplar decks | A **design standard** taken from those five decks, with archetypes and measurable rules, and a side-by-side comparison in review (`DESIGN_STANDARD.md`) |
| 7 | Every complex visual was drawn from nothing | Hours redrawing dashboards, KPI rows and chevrons that already exist in your decks | **Reuse before drawing**: your exemplar slides and components, then the 8,523-item library, then icons (`LIBRARY_GUIDE.md`, Phase 2b) |

The current version also fixes one engineering bug in version 1: a slide duplicated with `add_slide.py` shares its chart with the original, so changing one chart's data changes both. The toolkit now copies the chart part first. This was tested.

---

## Part 2. What past decks taught

Lessons from earlier template decks. Each one is now a rule in Part 4.

| What happened | Rule it produced |
| --- | --- |
| A deck built with a generator on top of a template, then rebuilt with python-pptx to inherit the master layouts: a slide on the wrong layout, a callout off the slide, missing placeholder headers | When a template exists, fill it. Never draw a deck from scratch on top of it |
| A deck built from scratch with a pixel-sampled palette: title wrapping, overlaps, legend overflow, axis label collisions | From-scratch builds cost QA rounds. Most of those defects are text fit, which a pre-render check catches |
| The prompt's palette and client name were wrong for the file; a layout slide-number field plus typed text produced a doubled page number | The file is the truth, not the prompt. Never type over a slide-number field |
| Structure done with the XML scripts, content filled by shape index: indexes stayed stable across cloned slides, string replace on near-identical sample text did not | Two-step method: structure with scripts, fill by shape id |
| XML surgery on a fixed 14-slide template: `</p:txBody>` in shapes versus `</a:txBody>` in table cells, stale string indexes, raw `&`, word limits. A handoff file with these constants made later decks fast | Every template gets a card with its constants and slot limits |
| A recolor to another brand: colors also had to change in layouts, masters, chart XML and SVG icons; a pixel diff proved untouched slides stayed identical | Check that the parts you did not mean to touch are identical |
| A deck review found targets that disagreed between slides, hidden older slides, clipped headers and a misplaced back cover | Pull every number by slide and read them side by side; list hidden slides |
| Slide replicas in Arial ran wider than the source typeface | Fit is font-specific; render with the real font |
| The user corrected a recurring phrase | Record client and user wording rules on the template card |
| Older sessions used script names that no longer exist | Read the current pptx SKILL.md every run; never hardcode script names from an old chat |

---

## Part 3. What the research says

- **Edit reference slides, don't generate from nothing.** PPTAgent (EMNLP 2025) treats deck generation as editing reference slides. It first sorts the template's slides into functional types and extracts a schema for each slide (each element's role and content), then writes an outline that assigns a reference slide to every new slide, then edits.
- **The outline and the schema matter most.** In PPTAgent's ablation, removing the outline dropped coherence from 4.48 to 3.36 (out of 5). Removing the schema dropped the success rate from 95.0 percent to 78.8 percent. Removing the compact slide representation dropped success to 74.6 percent, because raw slide XML is too verbose for the model to edit reliably (one example slide ran to 1,006 lines). This is why the process profiles the template once and fills from a spec instead of hand-editing XML.
- **Self-correction is bounded.** PPTAgent feeds execution errors back to the model and allows at most two correction rounds per slide. The process caps fix rounds the same way.
- **Code beats pictures, and refinement helps.** AutoPresent (CVPR 2025) found that generating slides as code gives better, editable slides than image generation, and that a self-critique pass improves element layout.
- **Generic judges are too kind.** PresentBench (2026) found that scoring decks with a generic AI judge on content, design and coherence is lenient, and that checks written for the specific deck are more reliable. An example check: "Is all content on slide 6 present in the source and consistent with it?" The reviewer uses a rubric written for each deck.

---

## Part 4. The process

```
Inspect → Template card (once) → Frame → Storyboard spec → Design and assets → Structure → Place and fill → Pre-render checks → Render and review → Fix (max 2 rounds) → Deliver
```

In the commands below, `deckkit.py` means `tools/deckkit.py` in this kit, and `S` is the pptx skill's scripts folder (`/mnt/skills/public/pptx/scripts` in the Claude sandbox).

### Phase 0. Inspect the inputs

1. List what you were actually given. The template file is the source of truth for colors, fonts, client name and layout; the prompt is not.
2. Read the current pptx skill: `/mnt/skills/public/pptx/SKILL.md`. Then the style skill if the user named one (`consultant-powerpoint`, `significa-ppt`).
3. Routing:

| Input | Route |
| --- | --- |
| A .pptx or .potx template to fill | Path A: this playbook |
| A slide image to reproduce as editable PowerPoint | Replica mode: sample colors and boxes from the image, build with pptxgenjs, compare renders side by side |
| A deck to recolor for another brand | Recolor mode: `make_house.py --rehue` or `--palette` across slides, layouts, masters, chart XML, SVGs and single-hue pictures; prove untouched slides are identical |
| No template, PowerPoint asked for or the deck must match the exemplars | Path B: `PATH_B_NO_TEMPLATE.md` (house template, never pptxgenjs from nothing) |
| No template, no format named, a quick internal deck | The Slides artifact type, if the session offers it; otherwise Path B |

### Phase 1. Template card (once per template, then reuse)

Build this the first time you see a template; store it next to the template and reuse it for every later deck.

```bash
python3 deckkit.py profile template.pptx -o template_profile.json
python3 /mnt/skills/public/pptx/scripts/thumbnail.py template.pptx template-thumbs
python3 /mnt/skills/public/pptx/scripts/slide_text.py template.pptx > template_text.md
```

`profile` gives, for every slide: hidden or not, layout name, and every shape with its id, kind, placeholder index, box in inches, font and size (inherited sizes resolved), and capacity in lines and characters per line. It also lists the template's fonts and whether each renders true to width here.

Then write the card, `template_card.md`, by hand from those three outputs (blank form in `templates/template_card.md`):

```markdown
# Template card: <name>
Size: 13.33 x 7.5 in | Fonts: Segoe UI (not installed: supply the .ttf files) | Theme colors: 03473A, 038569, BFBFBF
Hidden slides: 4, 8 | Slide-number fields: layout "Content" shape 7 (never type over it)

| Slide | Functional type | Use for | Slots (shape id: role, capacity) |
| --- | --- | --- | --- |
| 1 | Cover | Every deck | 2: title, 2 lines x 38 chars; 3: client and date, 1 line |
| 3 | Section divider | 10+ slide decks | 2: section name, 1 line x 30 |
| 5 | Three cards + table | Comparison of 3 options | 4/7/10: card titles, 1 line x 22; 5/8/11: card text, 4 lines x 40; 12: table 5 x 3 |
| 9 | Chart + takeaway | One trend or ranking | 3: native chart (replace data); 6: takeaway box, 3 lines x 45 |
| 14 | Closing | Every deck | 2: name and title |

Rules learned on this template:
- Scope text 58 words or fewer; labels 2 lines or fewer; exactly 4 swimlanes
- Wording: the client's or user's wording rules (phrases to avoid, terms to use)
```

**Font gate.** If `profile` warns that a font is not installed, ask the user for the font files (for example, Segoe UI) and install them with `mkdir -p ~/.fonts && cp *.ttf ~/.fonts && fc-cache -f`. Without them, treat render-based text fit as approximate and leave about 10 percent spare room in every box. Calibri, Cambria, Arial, Times New Roman and Courier New are safe here because metric-compatible twins are installed.

### Phase 1b. Frame the deck

Settle five facts from the prompt; ask at most one question, and only if a wrong guess would waste the deck. State assumptions in one line.

| Fact | Default if not given |
| --- | --- |
| Audience and the decision they make | Executive team approving a recommendation |
| Live talk or pre-read | Pre-read, moderate density |
| Length | 8 to 12 slides (live: 1.5 to 2 minutes per slide) |
| Brand | The template, unchanged |
| Evidence | Only supplied facts; anything else marked "Illustrative" or left as `[__]` |

### Phase 2. Storyboard spec

The storyboard is the most important judgment step (the ablation numbers above). Write it as a table and show it to the user before building when the deck is over 10 slides or the user is present.

1. Governing thought: one or two sentences with a recommendation, checked with situation, complication, question, answer.
2. Two to four sections, each one claim, grouped by one logic.
3. One row per slide:

| # | Takeaway title (15 words or fewer, no period) | Evidence and source | Visual | Template slide (from the card) | Fits? |
| --- | --- | --- | --- | --- | --- |
| 1 | Cover | | | 1 | |
| 2 | Three of eight lines produce 70 percent of export revenue | Market data, 2025 | Chart + takeaway | 9 | Title 58 chars vs 2 x 38: yes |

4. **Fits?** Check every title and text block against the slot capacity on the card before building. A title that does not fit is rewritten now, never shrunk later.
5. Titles test: read the titles alone; they must read as the argument.
6. Vary the template slides; don't put every section on the same layout.

### Phase 2b. Design and assets

For every storyboard row, decide how the slide gets its look before anything is built. Add two columns to the storyboard: **Archetype** and **Source**.

1. **Archetype.** Pick the closest archetype in `DESIGN_STANDARD.md` section 2 and open the house slide of that archetype (`house/house_neutral_sheet.png`). Note the structure you will match (panels, KPI row, chart plus insights, banner).
2. **Source**, in this order of preference:

| Source | When | How |
| --- | --- | --- |
| A template slide | The template has a slide of this type | Phase 3 duplicates it; Phase 4 fills it |
| A whole house slide | The template is the same family as the exemplar (the house template and a house piece) and the house slide matches the archetype | Duplicate a title-only template slide, then `deckkit place … --clear` the house slide onto it; its native charts come with it, styled; fill new text and data |
| A component | One block is missing (KPI row, chevrons, scoring panel, logo grid) | `deckkit search` with `--sheet`, look, then `deckkit place` into the empty box |
| Drawn | Nothing fits | Build with native shapes following the measurable rules in the design standard |

3. **Icons and logos.** List the icons each slide needs (one style for the whole deck) and the logos (competitors, peers, clients). Find icons with `deckkit icons`; get logos from the companies' own sites or the client, as SVG or PNG.
4. **Charts.** Each chart row names its type, the highlighted series and the unit line. Charts are native: a template chart or a carried house chart gets new data through `fill`, so its styling stays.

```bash
python3 tools/deckkit.py search --kb house/library --kb ~/kb/slide_engine_kb --category kpi_metrics --limit 8 --sheet cands.jpg
```

Placing an exemplar slide into a template of a **different** family works mechanically, but the slide takes the target theme's colors and fonts, and layout-driven items (section badge, footer, logo) come from the target layout, not the exemplar. Check those in the render.

### Phase 3. Structure

All structural work happens before any content goes in.

```bash
S=/mnt/skills/public/pptx/scripts
python3 -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall('unpacked')" template.pptx
python3 $S/add_slide.py unpacked/ slide9.xml --after slide9.xml     # one call per extra copy
# edit <p:sldIdLst> in unpacked/ppt/presentation.xml to the storyboard order; drop unused slides
# remove show="0" from any hidden slide you keep
python3 $S/clean.py unpacked/
(cd unpacked && rm -f ../structured.pptx && zip -qXrDy ../structured.pptx .)
python3 deckkit.py profile structured.pptx -o structured_profile.json   # shape ids per new slide number
```

Rules: never copy a slide file by hand; never duplicate after editing content; zip from inside the folder after deleting the old output.

### Phase 4. Place and fill

First place the exemplar slides and components chosen in Phase 2b (`deckkit place`, `addimage` for icons and logos). Then profile the deck again so every shape, placed ones included, has an id. Then fill from a spec.

Write `spec.json` from the storyboard, addressing shapes by the ids in `structured_profile.json`:

```json
{"slides": [
  {"slide": 2,
   "text": {"2": "Three of eight lines produce 70 percent of export revenue",
            "3": [{"runs": [["Concentration: ", {"bold": true}], ["CX, software and engineering lead", {}]]},
                  "Growth since 2022 came from existing clients"]},
   "table": {"4": [["Line", "Revenue", "Owner"], ["CX", "1.9 bn", "Agency A"]]},
   "chart": {"5": {"categories": ["CX", "Software"], "series": {"Revenue (USD bn)": [1.9, 1.6]}}},
   "delete": [12],
   "notes": "Speaker notes here"}
]}
```

```bash
python3 deckkit.py fill structured.pptx spec.json -o out.pptx
```

What `fill` does: rewrites each paragraph inside its existing runs, so font, size and color stay the template's; clones the last paragraph when there are more items than paragraphs and removes spare ones; leaves slide-number fields alone; writes table cells; replaces native chart data, including the embedded workbook (and copies a chart that a duplicated slide shares first); deletes unused slot shapes and drops `<p:timing>` if an animation pointed at one.

When a slide needs something `fill` can't do (a new diagram, a swimlane redrawn), edit that slide's XML directly with these rules:

- Parse with `defusedxml.minidom` or lxml; never round-trip through `xml.etree.ElementTree` (it rewrites namespace prefixes).
- Escape `&` as `&amp;` in every replacement string.
- Shapes close with `</p:txBody>`, table cells with `</a:txBody>`.
- Never reuse a string index after the string changed; replace by unique strings.
- One `<a:p>` per list item, copying the sibling `<a:pPr>`; bullets inherit from the layout, never a typed `•`.
- When a slide breaks, restore it from the pristine template: `unzip -oq template.pptx ppt/slides/slideN.xml`.

Content rules on every slide: takeaway title, one message, a visible so-what, a source line on data slides, no all-caps text, no invented numbers, body text no smaller than the template's own size.

### Phase 5. Pre-render checks (fast, all scripted)

```bash
python3 deckkit.py fitcheck out.pptx --baseline structured.pptx   # predicted overflow and sideways growth per box, before any render
python3 deckkit.py leftovers template.pptx out.pptx   # sample text left unchanged, lorem, [insert], click to add
python3 deckkit.py integrity template.pptx out.pptx   # theme, masters, layouts byte-identical to the template
python3 deckkit.py numbers out.pptx             # every number by slide; flags raw floats and unformatted chart labels
python3 deckkit.py overlaps out.pptx --baseline template.pptx   # new text or object collisions only
python3 /mnt/skills/public/pptx/scripts/office/validate.py out.pptx --original template.pptx
```

For a slide built from a placed exemplar slide, run `overlaps` against that exemplar file instead: `--slides 7 --baseline house/library/slides/house_neutral/s010.pptx --baseline-slide 1`.

Fix every OVERFLOW by cutting words or choosing a bigger slot, never by shrinking type below the template's size. `integrity` must say OK unless the task was to change the template itself (a recolor).

### Phase 6. Render and review

```bash
python3 /mnt/skills/public/pptx/scripts/office/soffice.py --headless --convert-to pdf out.pptx
rm -f slide-*.jpg && pdftoppm -jpeg -r 110 out.pdf slide
```

Look at every slide image. For high-stakes decks, give the images, the storyboard and the source to a separate reviewer (a subagent) that never saw the build, with a rubric written for this deck:

```markdown
For each slide, answer yes or no and quote the problem:
1. Does the title state the takeaway in the storyboard, and fit on its lines?
2. Is every number on the slide in the source, with the same value as on other slides?
3. Any text cut off, overlapping, or touching an edge or another shape?
4. Any sample text, empty slot or orphan shape from the template?
5. Same title position, font and chart label style as other slides of this type?
6. Does it follow the template card's wording rules?
7. Put it beside the closest exemplar page of the same archetype. Would it look plainer, emptier or messier
   in that deck? Name what is missing (panels, icons, KPI objects, chart labels, banner, sources).
Then for the deck: do the titles alone tell the argument, and does it end with the decision and next steps?
```

### Phase 7. Fix, at most two rounds

Fix what the checks and the reviewer found, re-run Phase 5, re-render only changed slides. After two rounds, deliver and list what is still open rather than looping.

### Phase 8. Deliver

Send the .pptx (and PDF if asked). Reply with: the governing thought in one sentence, slide count, assumptions, placeholders still to fill (`[__]`), anything the font gate made approximate, and one next step. Update the template card with any new rule learned.

---

## Part 5. Failure modes and their prevention

| Failure | Effect | Prevention |
| --- | --- | --- |
| Drawing a new deck on top of a template | Wrong masters, missing headers, drift from brand | Fill the template (Phase 4) |
| Trusting the prompt over the file | Wrong palette or client name | Phase 0: the file is the truth |
| Editing content before duplicating slides | Copies carry the edited text | Structure first (Phase 3) |
| Copying a slide file by hand | File won't open | `add_slide.py` only |
| Duplicated slide shares the chart part | Changing one chart changes both | `deckkit fill` copies the part first |
| String replace on near-identical sample text | Wrong slide or shape edited | Fill by shape id |
| `text_frame.text = ...` in python-pptx | Formatting collapses to one plain run | `deckkit fill` writes inside runs |
| ElementTree round trip | Namespace prefixes rewritten, deck corrupt | lxml or `defusedxml.minidom` |
| Raw `&` in replacement text | Slide XML invalid | Escape as `&amp;` |
| `</p:txBody>` versus `</a:txBody>` mixed up | Slide corrupt | Shapes `p:`, table cells `a:` |
| Typing over a slide-number field | Doubled page number | `fill` skips fields; card lists them |
| Emptying a slot instead of deleting it | Empty card or frame on the slide | `delete` the whole group |
| Deleted animated shape, `<p:timing>` kept | PowerPoint repair prompt | `fill` drops `<p:timing>` |
| Hidden template slides kept by accident | Old content in the delivered deck | Card lists hidden slides; storyboard decides |
| Text too long for its slot | Overflow, shrunken type | Capacity check in the storyboard, `fitcheck` before render |
| Rendering without the template's font | QA shows false fit or false overflow | Font gate (Phase 1) |
| Numbers that disagree across slides | Credibility loss in the room | `numbers` plus rubric item 2 |
| Zipping over an old file or from outside the folder | Deleted parts survive | `rm` first, zip from inside |
| Validating without `--original` | Template's own errors hide real ones | Always pass the template |
| Script names copied from an old chat | Commands fail | Read the current pptx SKILL.md |
| Endless fix loops | Time lost | Two rounds, then deliver with open items listed |

---

## Part 6. Annotated run log

The call order for a prompt like: "Use the attached template. Build a 10-slide steering committee deck on XXX from the attached notes."

| # | Call | What happens |
| --- | --- | --- |
| 1 | Reply line | States the plan in one sentence |
| 2 | Read the pptx SKILL.md (and the style skill if named) | Current scripts and rules |
| 3 | Task list | Inspect, card, storyboard, structure, fill, checks, review, deliver |
| 4 | Look for an existing template card | Reuse it; skip to step 8 if found |
| 5 | `deckkit profile`, `thumbnail.py`, `slide_text.py` on the template | Slot map, picture of layouts, sample text |
| 6 | Read the thumbnail images | Functional type of each slide |
| 7 | Write `template_card.md`; font gate | Constants, capacities, rules; install fonts or flag |
| 8 | Read the notes and sources | Evidence |
| 9 | Storyboard table with template slide and fit per row | Shown to the user if over 10 slides |
| 9b | Archetype and source per row; `deckkit search --sheet` and look; icon and logo list | Every slide has a reference look before building |
| 10 | Unzip, `add_slide.py` x N, edit `<p:sldIdLst>`, `clean.py`, zip | Structured deck in storyboard order |
| 11 | `deckkit place` exemplar slides and components; `iconpng` + `addimage` for icons and logos | Designed structure in place |
| 11b | `deckkit profile structured.pptx` | Shape ids per final slide number, placed shapes included |
| 12 | Write `spec.json`; `deckkit fill` | All content in, formatting kept |
| 13 | Direct XML edits only for custom diagrams | Using the XML rules |
| 14 | `fitcheck`, `leftovers`, `integrity`, `numbers`, `overlaps --baseline`, `validate.py` | Fix and re-run until clean |
| 15 | Render to images; read every slide | Visual pass |
| 16 | Fresh reviewer with the deck rubric and the house slides side by side | Independent findings, including "looks plainer than the exemplar" |
| 17 | Fix round 1 (and 2 if needed); re-check; re-render changed slides | Polished deck |
| 18 | Send the file; final reply; update the template card | Delivery and learning kept |

---

## Part 7. What to give Claude for the best result

1. The template as a .pptx or .potx file, attached. A described template sends the work down the from-scratch path.
2. The template's font files if it uses a non-Office font (for example, Segoe UI).
3. The template card from earlier decks, if one exists.
4. The source material, so numbers are real.
5. Audience, decision, live or pre-read, and length.

User prompt:

```text
Use the attached template [name].pptx (fonts attached; template card attached if we have one).
Build a [N]-slide deck on [topic] for [audience], who need to decide [decision]. [Live talk / pre-read].
Use only facts from [attached source]; leave [__] for anything missing.
Follow the template deck playbook. Show me the storyboard with the template slide for each row before building.
```

---

## Part 8. Agent brief

The paste-ready brief is in `AGENT_BRIEF.md`.

---

## Limits

- `deckkit` was tested on a stand-in template, on the house template, and on whole slides placed between them (all validations passed; native charts and SVG icons carried over).
- `fitcheck` assumes single line spacing (1.2 x font size) and ignores autofit; it predicted the test overflows exactly, but custom line spacing will skew it. The render remains the final word.
- Without the template's font installed (Segoe UI for the house template), renders use a substitute with different widths: tables and wrapped labels can look longer than in PowerPoint. Install the fonts before judging fit.
- Placing a whole exemplar slide: a shape that was a placeholder in the source (the "02" section badge) can pick up the target layout's bullet style. Check badges and remove stray bullets after placing.
- Library category labels are heuristic. The agent must look at thumbnails before choosing.

---

## Sources

- [PPTAgent: Generating and Evaluating Presentations Beyond Text-to-Slides (arXiv 2501.03936)](https://arxiv.org/html/2501.03936v3)
- [AutoPresent: Designing Structured Visuals from Scratch (CVPR 2025)](https://cvpr.thecvf.com/virtual/2025/poster/34329)
- [PresentBench (arXiv 2603.07244)](https://arxiv.org/html/2603.07244v1)
- [python-pptx: working with placeholders](https://python-pptx.readthedocs.io/en/latest/user/placeholders-using.html)
- [python-pptx: chart API, replace_data](https://python-pptx.readthedocs.io/en/latest/api/chart.html)

---

## Appendix A. Test run that verified the toolkit

On a 3-slide stand-in template: the content slide was duplicated with `add_slide.py` (which reported the shared chart), then filled from a spec with text, bold runs, a table, two different chart datasets and a deleted table.

```text
slide 2 shape 5: chart part was shared, copied first
--- fitcheck
slide  1 shape   2 TIGHT    needs 1.47in of 1.51in (97%)
slide  2 shape   2 OVERFLOW needs 2.20in of 1.15in (191%)
slide  3 shape   2 OVERFLOW needs 2.93in of 1.15in (255%)
--- leftovers:  slide 4 shape 3 unchanged from template: 'contact@firm.com'
--- integrity:  OK, 13 theme/master/layout parts identical to template
--- validate:   All validations PASSED
--- charts:     slide 2 -> chart2.xml [CX, Software, Engineering, Other]; slide 3 -> chart1.xml [2022, 2024, 2026]
```

The render confirmed both predicted overflows: the 44 pt titles needed three and four lines in a box that holds one.
