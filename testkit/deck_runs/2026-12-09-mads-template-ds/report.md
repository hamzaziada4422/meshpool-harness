# MADS events deck, product default model (DeepSeek via the meshpool gateway), template attached
Branch claude/deck-rethink @ 25315d50, harness_version 0.0.29. Inputs: Report1_reconstructed.docx + bench-tools/testkit/masters/hrc_master.pptx (13.333x7.5, HRC_ layouts). Prompt verbatim from case.json. MH_DECK_WRITER_MODEL unset, MH_BUDGET_USD=0.5, isolated temp home.

## Result: failed
- Wall clock 100 s (1.7 min). Ledger cost US$0.0098 (13 calls, 29,323 in / 1,707 out tokens). Not killed.
- ok=false, result mode null (not "thin"; no timeline.json and no stage lines were written, so the path taken is unknown). Final reply: "NOT READY TO SEND: this deck failed checks that must pass (the slide count is not the one asked for)... saved as deck (DRAFT, failed checks).pptx". It says "Checks that did not fully pass: none (885 items)", contradicting the failure, and never says whether the template was used.
- 6 slides (case expects 6-8, yet the engine called the count wrong).

## Checks
- HRC layout names kept: FAIL. Layouts are python-pptx defaults (Title Slide ... Blank); every slide is on "Blank"; design is the engine default navy/orange.
- Template content absent: PASS.
- Every chart bar labelled: PASS on slides 2 and 3 (slide 2 category names rotated, small).
- No repeated chart or table: FAIL per layoutcheck (slide 3 repeats slide 2's graphic).
- Confidential mark: none (PASS).
- Counts: FAIL. Slide 2 says total 753 over 13 events and "15 listed events"; the docx has 16 events and 823 over 14 counted (Finomics 200+, Research 85 sign-ups, ...). It also averages partner events as both 95 and 96 on the same slide (one figure, one value: FAIL). Partner average 383/4=96 is right.
- Stacked-bar labels: no stacked bar was produced.

## layoutcheck.findings
(3, 'this page draws the same graphic as page 2: a deck never shows one visual twice; use a different layout, chart or map here')
(4, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')
(5, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')

## Defects per slide (render viewed)
1. Title plus an orange "Answer" bar, then an empty page; no exhibit. Not a cover.
2. Column chart of 14 events, rotated labels; says 753/13 events and 15 listed events (wrong); 95 vs 96 inconsistent.
3. Two-bar chart of group averages (45 vs 40) built from only two workshops, a flattering, thin comparison; repeats slide 2's graphic per layoutcheck.
4. Title only; body empty (Board Game Night story has no chart or text).
5. Title only; body empty (Industry talks).
6. Title and "The plan for 2027" only; body empty. No recommendations shown.
Four of six slides (1, 4, 5, 6) have empty bodies. The deck is unusable as delivered, though the engine flagged it as a draft.
