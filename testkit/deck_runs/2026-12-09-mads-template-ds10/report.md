# ds10: MADS deck on the real AUC template, DeepSeek via meshpool gateway, claude/template-on-integration @ 78efbaaa (Contrast finding also covers text on the filled shape behind it)
(14c9172b, the slide-based template fix, and b94b6a7f are both ancestors of 78efbaaa.)
## Prompt used (verbatim, B8). Attachments: Report 1.docx and "AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx"
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

Template slide size: 13.333 x 7.5 in (38 slides, every layout named "Blank"). Deck slide size: 13.333 x 7.5 in. The template file is not in this repo.
(This report was written by hand afterwards: the runner's report step crashed on a bug, now fixed in ~/harvey/run-deck.sh, so the bundle was first pushed without a report.md.)

## Result
- 406 s (6.8 min), ledger US$0.0783 (29 calls), ok=true, mode null. DeepSeek only, no Anthropic key.
- Path: FELL BACK. "thin deck path: no deck came out; the full pipeline took over" at 142 s. Steps: thin 25 s, facts 20 s, storyline 14 s, reviewers 167 s + 22 s, code writer 40 s.
- Reply (exact): "Note: the deck has 6 slides, not the 8 asked for. Built deck.pptx: 6 slides, for the DEVELOPING AN ENTREPRENEURIAL MINDSET look (see the checks on the file below), checked after rendering.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout. Not found in the file: a closing slide on the template's closing layout. Layout problems still open in the file: slide 4: this page draws the same graphic as page 3: a deck never shows one visual twice; use a different layout, chart or map here." The prompt asks 6 to 8 slides, so "not the 8 asked for" is wrong; the middle of the sentence is garbled.

## Layouts per slide
Slides 1 to 6: all "Title and Content". No slide is on a template layout (the template has only Blank).

## Is slide 1 / the last slide the template's own? NO to both
- Slide 1 is a content slide ("Back the formats that filled the room ..."). The deck has no cover: no AUC logo, no photo, no tag line, no accreditation logos. The deck has 0 pictures on any slide.
- The last slide is a decisions slide, not the template's "Thank you." slide.
- The reply still says "the cover is on its cover layout", which is false for this file.
So the cover and closing change in 14c9172b (keep the template's own first and last slides, change only the title text) did not take effect in this run.

## Defects (renders viewed)
- Slide 6 (last): about half the slide is empty, the bullets at the bottom run over the So-what bar and the source line, and the bottom text overprints itself.
- Slide 5: the right-hand bullets overlap each other (text on top of text).
- Slide 4: right-hand bullets overlap each other and the divider lines.
- Slide 3: fine. Slide 2: horizontal bar chart takes about two thirds of the slide with empty space under it, and the title is touched by a stray mark at the left. Slide 1: fine, small text.
- Slide 4 repeats slide 3's bar chart type (flagged).
- Contrast: readable.

## layoutcheck.findings
- (4, this page draws the same graphic as page 3)
It does NOT flag the overlaps on slides 4, 5 and 6 or the empty half of slide 6.
