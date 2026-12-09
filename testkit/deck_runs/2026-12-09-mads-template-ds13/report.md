# 2026-12-09-mads-template-ds13: Meshpool engine @ 2d2189a3 (The attached template's own first and last slides are cloned into the finished deck (pictures and all) whatever path built it; cover words from one small call [)
## Prompt used (verbatim). Attachments: Report 1.docx and AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

Template slide size: 13.333 x 7.500 in (38 slides, layouts: ['Blank']). Deck slide size: 13.333 x 7.500 in. The template file is not in this repo.

## Result
- ok=True, mode=None, harness_version=0.0.29, time 410 s, ledger US$0.0662 (26 calls). DeepSeek only, no Anthropic key.
- Path: FELL BACK to the full pipeline: thin deck path: no deck came out; the full pipeline took over
- Steps: writing the deck (thin path) 40s, working out what the facts mean 17s, planning the storyline 9s, reviewers read the storyline (round 1) 172s, reviewers read the storyline (round 2) 15s, writing the deck as code 48s
- Reply (exact): Built deck.pptx: 9 slides, for the DEVELOPING AN ENTREPRENEURIAL MINDSET look (see the checks on the file below), checked after rendering.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout, the closing slide is on its closing layout. Layout problems still open in the file: slide 2: the text 'Ask:' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills; slide 5: the text 'Participated' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills; slide 2: the texts 'No spend or satisfaction ' and 'So what: fund the capped ' overlap: move one clear of the other; slide 7: the text 'What the matrix means' sits on top of a table/chart: move it clear of the exhibit, or shrink the exhibit (and 2 more).

## Layouts per slide (deck)
1. Blank | Fund capped professional and partner formats, cap social nights, and c | text boxes 1, charts 0, tables 0, pictures 3
2. Title and Content | Fund capped professional and partner formats, cap social nights, and c | text boxes 16, charts 0, tables 0, pictures 0
3. Title and Content | Partner events put MADS in front of 3,500+ students, 38x our own best  | text boxes 9, charts 1, tables 0, pictures 0
4. Title and Content | Capped professional events filled to capacity (63 avg) while uncapped  | text boxes 8, charts 1, tables 0, pictures 0
5. Title and Content | The research competition lost 84% of sign-ups before participation, an | text boxes 15, charts 0, tables 0, pictures 0
6. Title and Content | Board Game Night #2 drew 15, 57% below #1, a timing hypothesis that ne | text boxes 10, charts 1, tables 0, pictures 0
7. Title and Content | The 3,500-reach channel lives outside MADS, so institutionalise partne | text boxes 10, charts 0, tables 1, pictures 0
8. Title and Content | Fund capped professional and partner events, pilot the research compet | text boxes 2, charts 0, tables 0, pictures 0  <- possibly empty (title/source only)
9. Blank | Thank you | text boxes 1, charts 0, tables 0, pictures 1
Possibly empty body slides (heuristic, check the render): [8]

## Template's own first and last slide?
- slide 1: template has 3 picture(s), deck has 3; all template pictures present in deck slide: True. Template shapes 8 vs deck 8. Template text: ['DEVELOPING AN ENTREPRENEURIAL MINDSET', 'Defining MVP Specs & Creating a Product Roadmap.', 'Idea Phase III\nWeek #4  ·  Waleed Khalil'] | Deck text: ['Fund capped professional and partner formats, cap social nights, and c']
- last slide: template has 1 picture(s), deck has 1; all template pictures present in deck slide: True. Template shapes 6 vs deck 6. Template text: ['WEEK #4 · IDEA PHASE III, MVP SPECS, ROADMAP & BRANDING', 'Thank you.', 'THANK YOU', 'Questions & discussion.'] | Deck text: ['Thank you']

## layoutcheck.findings
- (2, "the text 'Ask:' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (5, "the text 'Participated' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (2, "the texts 'No spend or satisfaction ' and 'So what: fund the capped ' overlap: move one clear of the other")
- (7, "the text 'What the matrix means' sits on top of a table/chart: move it clear of the exhibit, or shrink the exhibit")
- (7, "the table is taller than its frame (about 3.4 in once cells wrap) and runs under the text 'What the matrix means': shorten the cells, drop a row or move the text")
- (8, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')
