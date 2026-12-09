# MADS deck, DeepSeek default via meshpool gateway, template attached. claude/deck-rethink @ d04d5170 (harness_version 0.0.29)
Same setup as ds run 1 (temp home, MH_BUDGET_USD=0.5, no MH_DECK_WRITER_MODEL, same docx and hrc_master.pptx, case.json prompt).

## Result: failed again, but slower and more complete
- Wall clock 656 s (10.9 min). Ledger cost US$0.0728 (23 calls, 184,684 in incl. 35,328 cached / 21,266 out). Not killed by the watcher.
- run.json mode: null. ok=false. Path: NOT the thin path. timeline.json shows the full pipeline: facts meaning 35 s, storyline plan 7 s, reviewers round 1 216 s and round 2 47 s, "writing the deck as code" 268 s; no fallbacks or timeouts recorded. stderr held no "thin deck path" or "code deck round" lines (1 KB, only warnings), so I cannot see whether the thin path ran first and fell back; the timeline suggests the full pipeline from the start.
- Reply: "NOT READY TO SEND ... the slide count is not the one asked for ... Built deck.pptx: 5 slides, in the Harbor Ridge Capital look (its slide master, colours, fonts) ... Note: the requested company template/look was NOT used". So it names the template honestly as not used, but also claims "in the Harbor Ridge Capital look", an unrelated brand name that is not the template's (the HRC prefix) and appears nowhere in the file. Also says "none" failed of 3,863 items. 5 slides is below the 6-8 asked, so the count complaint is right this time.

## Checks
- HRC layout names: FAIL. Layouts are python-pptx defaults, every slide on "Blank", engine's default navy/orange.
- Template content absent: PASS.
- Every slide has a body: FAIL. Slide 1 has a grey empty box (its exhibit missing); slide 5 is title only.
- Counts vs docx: slide 4 is internally inconsistent and compares options by invented plans; slide 3's table lists all 16 events but overflows the page. Total 823 over 14 counted never appears; "average above 60" claims rest on assumptions (two new partner events at 61 each). The 6-uncapped-events average (32) vs 36 for 8 MADS-run events on the same deck shows differing groupings; partner average 96+ with Finomics 200+ is right (383/4).
- Repeated chart or table: FAIL per layoutcheck (slide 4 repeats slide 3's graphic).
- Overflow: slide 3 table runs off the bottom (Orientation, Board Game rows overlap the So-what bar; CineMADS and Study Cafe fall below it).
- No confidential mark: PASS.
- Chart bars labelled: PASS (slide 2 charts, four bars).

## layoutcheck.findings
(4, "the page says 'average to 79' but its own data gives 8, 548.7, 73: recompute it from every row of the data (a row left out changes it) and state the right figure")
(4, 'this page draws the same graphic as page 3: a deck never shows one visual twice; use a different layout, chart or map here')
(5, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')

## Defects per slide (render viewed)
1. Title and one empty grey box; no content.
2. Two small bar charts (capped workshops, Board Game Night), fine and labelled; bullets small.
3. 16-row table overflows the slide; rows hidden behind the So-what bar and the footer; coverage text crammed in the right column.
4. Options table A/B/C built on hypothetical events; invented 60 threshold; repeats slide 3's graphic per layoutcheck.
5. Title only, empty body.
Two of five slides are blank or empty and one overflows.
