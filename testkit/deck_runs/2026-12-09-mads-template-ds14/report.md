# 2026-12-09-mads-template-ds14: Meshpool engine @ b495b867 (Cover words are whole words (max 9); a slide still empty after repair is cut and the reply says so; over-range slide counts are noted; findings listed worst fir)
## Prompt used (verbatim). Attachments: Report 1.docx and AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

Template slide size: 13.333 x 7.500 in (38 slides, layouts: ['Blank']). Deck slide size: 13.333 x 7.500 in. The template file is not in this repo.

## Result
- ok=True, mode=None, harness_version=0.0.29, time 421 s, ledger US$0.0805 (27 calls). DeepSeek only, no Anthropic key.
- Path: FELL BACK to the full pipeline: thin deck path: no deck came out; the full pipeline took over
- Steps: writing the deck (thin path) 38s, working out what the facts mean 24s, planning the storyline 10s, reviewers read the storyline (round 1) 220s, reviewers read the storyline (round 2) 20s, writing the deck as code 55s
- Reply (exact): Built deck.pptx: 9 slides, for the DEVELOPING AN ENTREPRENEURIAL MINDSET look (see the checks on the file below), checked after rendering.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout, the closing slide is on its closing layout. Layout problems still open in the file: slide 2: the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills; slide 2: the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills; slide 2: the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills; slide 2: the text 'Redesign' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills (and 5 more).

## Layouts per slide (deck)
1. Blank | Scale the formats that fill rooms and reach 3,500 | text boxes 1, charts 0, tables 0, pictures 3
2. Title and Content | Scale the formats that fill rooms and reach 3,500 through partnership, | text boxes 24, charts 0, tables 0, pictures 0
3. Title and Content | Owned events run from 15 to 93, while partnership ushering reaches 3,5 | text boxes 6, charts 1, tables 0, pictures 0
4. Title and Content | The research competition fills the room with 85 sign-ups but loses 84% | text boxes 9, charts 0, tables 0, pictures 0
5. Title and Content | Partnership ushering reached 3,500 students at near-zero programming c | text boxes 9, charts 1, tables 0, pictures 0
6. Title and Content | Three of four formats justify defence in 2027; the research competitio | text boxes 10, charts 0, tables 1, pictures 0
7. Title and Content | Beltone's 3,500 is partner venue, not MADS-owned; the 50/40 rooms cap  | text boxes 8, charts 0, tables 0, pictures 0
8. Title and Content | Fund the four formats that fill rooms and cut the 15-25 socials, so th | text boxes 9, charts 0, tables 1, pictures 0
9. Blank | Thank you | text boxes 1, charts 0, tables 0, pictures 1
Possibly empty body slides (heuristic, check the render): none

## Template's own first and last slide?
- slide 1: template has 3 picture(s), deck has 3; all template pictures present in deck slide: True. Template shapes 8 vs deck 8. Template text: ['DEVELOPING AN ENTREPRENEURIAL MINDSET', 'Defining MVP Specs & Creating a Product Roadmap.', 'Idea Phase III\nWeek #4  ·  Waleed Khalil'] | Deck text: ['Scale the formats that fill rooms and reach 3,500']
- last slide: template has 1 picture(s), deck has 1; all template pictures present in deck slide: True. Template shapes 6 vs deck 6. Template text: ['WEEK #4 · IDEA PHASE III, MVP SPECS, ROADMAP & BRANDING', 'Thank you.', 'THANK YOU', 'Questions & discussion.'] | Deck text: ['Thank you']

## layoutcheck.findings
- (2, "the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (2, "the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (2, "the text 'Scale' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (2, "the text 'Redesign' is unreadable on its fill (FFFFFF on F58550): use white on dark fills and dark text on light fills")
- (4, 'about half of the page body is empty: fill it with the exhibit it is meant to hold or resize the other content to use the space')
- (5, "the texts 'Beltone AI Hackathon 2nd ' and 'So what: count partnershi' overlap: move one clear of the other")
- (6, 'this page draws the same graphic as page 4: a deck never shows one visual twice; use a different layout, chart or map here')
- (7, 'about half of the page body is empty: fill it with the exhibit it is meant to hold or resize the other content to use the space')
- (8, 'this page draws the same graphic as page 4: a deck never shows one visual twice; use a different layout, chart or map here')
