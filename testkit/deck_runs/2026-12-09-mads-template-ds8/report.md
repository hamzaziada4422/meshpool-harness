# ds8: MADS deck on the REAL AUC template, DeepSeek via meshpool gateway, claude/template-on-integration @ b94b6a7f
## Prompt used (verbatim, B8 from the eval folder). Attachments: Report 1.docx and "AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx"
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

The template file is NOT in this repo (copied only to a temp folder, deleted after the run). It has 38 slides and every slide uses the layout "Blank": its design lives in the slides, not in layouts. Slide 1 is the AUC cover (logo, tag line, title, photo, accreditation logos); the last slide is "Thank you." with a footer.

## Result
- 540 s (9.0 min), ledger US$0.0661 (37 calls), ok=true, run.json mode null. DeepSeek only, no Anthropic key. Another Meshpool job (my own) did not overlap; the Mac may have had other work.
- Path: FELL BACK. Thin path 70 s, then "thin deck path: 7 blocking findings left after the repair rounds, e.g. slide 6: the page's code raised an error, so it is half drawn: KeyError: 'SOA Symposium'". Full pipeline: facts 26 s, storyline 9 s, reviewers 174 s + 103 s, code writer 46 s. "research gate: only 19 sourced figures, 68 wanted".
- Reply (exact): "Note: the deck has 7 slides, not the 8 asked for. Built deck.pptx: 7 slides, for the DEVELOPING AN ENTREPRENEURIAL MINDSET look (see the checks on the file below), checked after rendering.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout. Not found in the file: a closing slide on the template's closing layout. Layout problems still open in the file: slide 5: this page draws the same graphic as page 2...; slide 6: the text 'What the department will raise' sits on top of a table/chart...; slide 6: the text 'Venue cost: three events hit capacity at' sits on top of a table/chart...; slide 6: the table is taller than its frame (about 3.8 in once cells wrap) and runs under the text 'What the department will raise'..." (the reply text is garbled: "rendering.json next to the deck)" is cut). "Not 8 asked": the prompt asks for 6 to 8 slides, so 7 is fine.

## Layouts per slide
Slides 1-7: all "Title and Content". The template has no layouts to choose from (all Blank), so nothing here is the template's own slide.

## Checks (render viewed, template-vs-deck-ends.png)
- Cover: FAIL. There is no cover. Slide 1 is a content slide with a bar chart. The template's cover (logo, "DEVELOPING AN ENTREPRENEURIAL MINDSET", photo, accreditation logos) is not used anywhere.
- Closing: FAIL. The last slide is a recommendations slide; the template's "Thank you." slide is not used. The reply admits the closing is missing but still says "the cover is on its cover layout", which is false for this file.
- Look: the deck uses AUC-like green and orange accents and the template's title font, but no AUC logo, header/footer or photo. Does not look like the template.
- Empty parts: slide 3 has the whole left half empty (a chart that did not draw) next to "What the numbers say". 1 slide.
- Overlaps: slide 6 ("What the department will raise" bullets run over the last table row), flagged by layoutcheck. Slide 4's last bullet nearly touches the So-what bar.
- Repeated visual: slide 5 repeats slide 2's chart.
- Text contrast: readable here (dark green on grey).
- Figures: "74 per content event against 25 per social night" is consistent across slides 1 and 5. The "23" on slide 1 and "25" on slide 5 for social nights disagree (23 vs 25).

## layoutcheck.findings
(5, this page draws the same graphic as page 2)
(6, the text 'What the department will raise' sits on top of a table/chart)
(6, the text 'Venue cost: three events hit capacity at' sits on top of a table/chart)
(6, the table is taller than its frame (about 3.8 in once cells wrap) and runs under the text 'What the department will raise')
It does NOT flag the empty left half of slide 3, nor the missing cover and closing.

## Engine gap this shows
For a slide-based template (all layouts Blank, design in the slides) the engine finds no cover or closing layout and builds plain content slides. What Hamza asked for is: copy the template's own first slide and last slide, change only the title text, and build body slides in the template's look.
