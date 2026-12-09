# MADS deck ds6, DeepSeek default via meshpool gateway, claude/template-on-integration @ a0d3831c
Run alongside soak-0029 (Hamza's card answer), so timing is less exact. Template: bench-tools/testkit/masters/hrc_master.pptx (a test fixture, not the Den VC file).
## Result
- 508 s (8.5 min), ledger US$0.0581 (35 calls). ok=true, run.json mode null.
- Path: FELL BACK. Thin path ran 24 s, then "thin deck path: 2 blocking findings left after the repair rounds, e.g. slide 8: the page's code raised an error, so it is half drawn: TypeError: badge() missing 1 required positional argument: 'text'". Full pipeline: facts 27 s, storyline 8 s, reviewers 169 s + 144 s, code writer 42 s. Research gate: "only 0 sourced figures, 68 wanted".
- Reply (exact): "Built deck.pptx: 8 slides, for the Harbor Ridge Capital look (see the checks on the file below), checked after rendering. Checks that did not fully pass: none (5411 items; the details are in qa.json next to the deck). Checked in the file: the template's layouts are in the file, the cover is on its cover layout. Not found in the file: a closing slide on the template's closing layout."
## Checks
- HRC_ layout names in file: PASS (all 12). Cover on HRC_Cover: PASS. Closing slide on a closing layout: FAIL (slides 2-8 all on HRC_Hidden_Draft; the reply says so).
- Empty slides: 0 of 8 (first run with none). Slide count 8 (PASS). No template slides kept, no template text, no confidential header.
- Figures: partner-hosted 96 (383/4=95.75), MADS-run socials 24 (95/4), workshops 45 consistent across slides 4, 5, 7, 8. WRONG: slide 6 and its chart say 12 of 14 recorded events were internal-only and 2 external; the docx has 13 internal and 1 external among the 14 (SOA final), the other two external events have no attendance. 823 over 14 never shown. "Of 14 events ... 12" wrong.
## layoutcheck.findings
(8, 'this table repeats the table on page 7')
(5, "the text 'So what: fund larger rooms ...' sits on top of a table/chart")
(5, 'this page draws the same graphic as page 4: a deck never shows one visual twice')
(7, "the text 'The test is controlled, not a bet ...' sits on top of a table/chart")
## Defects per slide (render viewed)
1. Cover on the template cover layout; good. Source line faint.
2. Three numbered action cards; fine.
3. Title collides with the chart caption; labels "40-50 band" and "MADS-run socials" print over bar labels; last bullet cut off by the So-what bar.
4. Bar chart and bullets fine; 96 vs 24.
5. Column chart's category labels cut off at the bottom; So-what bar on top of the chart; same kind of graphic as slide 4.
6. Wrong 12/14 count and chart (13 and 1).
7. Decision table; text lines overlap the table's last row and the So-what bar.
8. Decision table repeats slide 7's rows; the badge crash was repaired, source line wraps.
