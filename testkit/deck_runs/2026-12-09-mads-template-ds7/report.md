# ds7: MADS deck, DeepSeek via meshpool gateway, claude/template-on-integration @ f9bc0caa
## Prompt used (verbatim from testkit/golden_cases/mads_events/case.json), attachments: Report1_reconstructed.docx and hrc_master.pptx
Here's a list of everything our student association (MADS) ran this year. I need to present to the department on what's working and what we should change next year. Build a short executive deck (6–8 slides) with a clear storyline: lead with the answer, back it with the attendance data, group the events in a way that shows a pattern, and end with recommendations. Use charts where the numbers support it. The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), but none of its content. It has nothing to do with the association or its topic.

Template file: hrc_master.pptx, a test master from our project folder (12 layouts, 0 slides), NOT the Den VC Lecture #4 file, which was never on this Mac. Because the test master has no slides, "keep the template's own cover and closing slide" can only mean its HRC_Cover and HRC_Disclaimer layouts. template-vs-deck-ends.png shows those two layouts (left) next to the deck's first and last slide (right).
Earlier tries on 76267469 and c7e8c65f were stopped by me before finishing because the target changed; a run on d66ad6c0 finished (584 s, US$0.0527, 34 calls) but its output folder was disturbed by my directory move, so only its reply text is reliable. Run alongside nothing else of mine; one other soak process may have been running on the Mac.

## Result
- 557 s (9.3 min), ledger US$0.0618 (37 calls). ok=true, run.json mode null.
- Path: FELL BACK. Thin path 25 s, then "thin deck path: 9 blocking findings left after the repair rounds, e.g. slide 8: the page's code raised an error ... ValueError: too many values to unpack (expected 2)". Full pipeline: facts 24 s, storyline 7 s, reviewers 165 s + 166 s, code writer 45 s. Research gate: "only 8 sourced figures, 68 wanted". The two storyline reviewer rounds take 331 of the 557 s.
- Reply (exact): "Built deck.pptx: 8 slides, for the Harbor Ridge Capital look (see the checks on the file below), checked after rendering. Checks that did not fully pass: none (4419 items; the details are in qa.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout, the closing slide is on its closing layout. Layout problems still open in the file: slide 2: the text 'So what:' is unreadable on its fill (C8963E on F1F3F6): use white on dark fills and dark text on light fills; slide 3: [same]; slide 4: [same]; slide 5: [same] (and 6 more)." It says 8 slides; the file has 9.

## Layouts per slide
1 HRC_Cover | 2-8 HRC_Title_Text | 9 HRC_Disclaimer (closing, only "Thank you"). First time the body slides are not on HRC_Hidden_Draft, but every body slide uses the same text layout (no chart or KPI layout, no variety).

## Checks
- Slide count: FAIL. 9 slides in the file (6-8 asked), while the reply says 8.
- Cover on template cover layout: yes (dark teal, serif, gold rule). The template's confidential header and its (empty) closing are not copied. Closing slide on HRC_Disclaimer: yes, but it only says "Thank you" with no content.
- Empty slides: slide 8 is a title with an empty grey box; slide 9 is a bare closing. 1 empty body slide.
- Contrast: FAIL. The "So what:" label is gold on light grey (C8963E on F1F3F6) on slides 2-7.
- Figures: the cover title says "median 50.0 vs 40, a 10.0 gap" but slides 2-3 say 71.5 vs 40, a 31.5 gap: one figure, two values (FAIL). Medians exclude Finomics 200+, so the comparison rests on three partner events. "All nine MADS-run events internal-only" is correct. 823 total never shown.
- Repeated visual: slide 5 repeats slide 3's graphic type per layoutcheck.

## layoutcheck.findings
 (2-7, the text 'So what:' is unreadable on its fill (C8963E on F1F3F6))
(3, the text 'So what: the 10-attendee median gap is t...' sits on top of a table/chart)
(5, this page draws the same graphic as page 3)
(8, the page has a title and no body)
(9, the page has a title and no body)

## Defects per slide (render viewed)
1. Cover good, but the title says 50.0 vs 40, 10.0 gap, contradicting slide 2; subtitle faint.
2. KPI cards plus clustered chart (low/median/high) fine; "So what" label low contrast; title close to the cards.
3. Two big bars take about 2/3 of the slide; the So-what bar cuts the last bullet and the chart's labels.
4. Table with all nine MADS-run events plus bullets; the total row touches the So-what bar.
5. Clustered bars for the two repeat pairs; fine.
6. Two tables of events; the bullet list overlaps the last table rows; dense.
7. Options table and bullets; fine, text small.
8. Title and an empty grey box; no content.
9. "Thank you" only, on the closing layout.
