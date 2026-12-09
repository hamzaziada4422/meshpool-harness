# 2026-12-09-mads-template-ds12: Meshpool engine @ 4f400855 (Build on the attached template deck, not the learned slide-less master (root cause of ds10/ds11); slide ranges are met by any count inside; invented figures rep)
## Prompt used (verbatim). Attachments: Report 1.docx and AUC MBA Lecture#4 MVP Specs, Product Roadmap and Branding - Refreshed.pptx
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with MADS.

Template slide size: 13.333 x 7.500 in (38 slides, layouts: ['Blank']). Deck slide size: 13.333 x 7.500 in. The template file is not in this repo.

## Result
- ok=True, mode=None, harness_version=0.0.29, time 520 s, ledger US$0.063 (38 calls). DeepSeek only, no Anthropic key.
- Path: FELL BACK to the full pipeline: thin deck path: no deck came out; the full pipeline took over; research gate: only 54 sourced figures, 68 wanted: built with what was found
- Steps: writing the deck (thin path) 37s, working out what the facts mean 29s, planning the storyline 6s, reviewers read the storyline (round 1) 170s, reviewers read the storyline (round 2) 102s, writing the deck as code 37s
- Reply (exact): Built deck.pptx: 8 slides, for the DEVELOPING AN ENTREPRENEURIAL MINDSET look (see the checks on the file below), checked after rendering.json next to the deck). Checked in the file: the template's layouts are in the file, the closing slide is on its closing layout. Not found in the file: a cover on the template's cover layout. Layout problems still open in the file: slide 6: the text '40, 50, 93' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills; slide 6: the text '50, 60, 70' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills; slide 6: the text '14 / 85 = 16%' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills; slide 6: the text '15-35' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills (and 6 more).

## Layouts per slide (deck)
1. Title and Content | Move 60% of the event budget and volunteer hours from free social nigh | text boxes 11, charts 1, tables 0, pictures 0
2. Title and Content | Structured events drew 40-93 attendees while free social nights drew 1 | text boxes 10, charts 1, tables 0, pictures 0
3. Title and Content | The research competition converted 14 of 85 sign-ups, 16%, and the lea | text boxes 8, charts 0, tables 0, pictures 0
4. Title and Content | Two of three academic seminars hit or exceeded full capacity; industry | text boxes 10, charts 1, tables 0, pictures 0
5. Title and Content | MADS ran logistics for a 3,500-person event it did not own, so executi | text boxes 12, charts 1, tables 0, pictures 0
6. Title and Content | Fund capacity and promotion first, redesign the competition before sca | text boxes 20, charts 0, tables 1, pictures 0
7. Title and Content | Fund capacity, boost promotion, redesign the competition and convert s | text boxes 13, charts 0, tables 0, pictures 0
8. Blank | Thank you | text boxes 1, charts 0, tables 0, pictures 1
Possibly empty body slides (heuristic, check the render): none

## Template's own first and last slide?
- slide 1: template has 3 picture(s), deck has 0; all template pictures present in deck slide: False. Template shapes 8 vs deck 26. Template text: ['DEVELOPING AN ENTREPRENEURIAL MINDSET', 'Defining MVP Specs & Creating a Product Roadmap.', 'Idea Phase III\nWeek #4  ·  Waleed Khalil'] | Deck text: ['Move 60% of the event budget and volunteer hours from free social nights to structured formats, fund larger venues, and redesign the research competition before scaling it', 'Source: MADS event report 2025-26 (Report 1.docx); whos-in.app, Event Attendance Statistics 2026, 1 Apr 2026', 'Attendance 
- last slide: template has 1 picture(s), deck has 1; all template pictures present in deck slide: True. Template shapes 6 vs deck 6. Template text: ['WEEK #4 · IDEA PHASE III, MVP SPECS, ROADMAP & BRANDING', 'Thank you.', 'THANK YOU', 'Questions & discussion.'] | Deck text: ['Thank you']

## layoutcheck.findings
- (6, "the text '40, 50, 93' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills")
- (6, "the text '50, 60, 70' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills")
- (6, "the text '14 / 85 = 16%' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills")
- (6, "the text '15-35' is unreadable on its fill (F58550 on F1F3F6): use white on dark fills and dark text on light fills")
- (7, "the text 'Boost promotion' is unreadable on its fill (FFFFFF on 8A96A8): use white on dark fills and dark text on light fills")
- (7, "the text 'Convert social nights' is unreadable on its fill (FFFFFF on 8A96A8): use white on dark fills and dark text on light fills")
- (4, 'this page draws the same graphic as page 2: a deck never shows one visual twice; use a different layout, chart or map here')
- (5, 'this page draws the same graphic as page 2: a deck never shows one visual twice; use a different layout, chart or map here')
- (6, "the text 'So what: move 60% of budget and voluntee' sits on top of a table/chart: move it clear of the exhibit, or shrink the exhibit")
- (6, "the table is taller than its frame (about 1.4 in once cells wrap) and runs under the text 'So what: move 60% of budget an': shorten the cells, drop a row or move the text")
