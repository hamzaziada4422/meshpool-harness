# MADS events deck on a third-party template (golden case mads_events), branch claude/deck-rethink @ 0bcb2429

Inputs: testkit/golden_cases/mads_events/Report1_reconstructed.docx (16 events, 823 recorded attendances) and
bench-tools/testkit/masters/hrc_master.pptx (a company-master test fixture, 13.333x7.5 in, 12 layouts HRC_Cover ... HRC_Hidden_Draft, 0 slides; not confidential, not pushed here).
Prompt: verbatim from case.json. Called through engines.forge.engine.solve(files=[docx, master]), claude-sonnet-5-5, MH_DECK_THIN default.

## Result: the run was stopped by the cost watcher, template NOT applied
- Wall clock 241 s (the B8 customer run took 68 min). Cost US$2.59 by the watcher's tally; the run was killed above the US$2.00 cap (the cost jumped between 5 s polls), so there is no run.json, no result mode and no final reply text. I cannot say whether the reply states the template was not used, and the mode ("thin") is unconfirmed.
- A deck.pptx (8 slides, 13.33x7.5) was already written to the work folder; it is the file reviewed here.

## Checks (case.json expect)
- Slides 6-8: PASS (8).
- Template layouts kept: **FAIL**. The file's layouts are python-pptx defaults (Title Slide, Title and Content, ..., Blank), every slide is on "Blank", and the design is the engine's default navy and orange. None of the HRC layout names appear.
- Template content absent: PASS (the master has no slides; no HRC text).
- Every chart bar labelled: PASS on slides 3, 4, 5. Slide 6 (stacked bars): two segment value labels are clipped ("0" at the bar ends) and category names wrap; readable but untidy.
- No repeated chart: **FAIL**. Slide 3 (attendance per event, columns) and slide 4 (recorded attendance by event, bars) plot the same 14 events and values. Slides 2 and 8 also carry the same five findings/recommendations table twice.
- No confidentiality mark: PASS.
- Counts and averages match the docx: PASS. 16 events, 823 over 14 counted events (=59 average), partner-hosted 383/4 = 96 (four partner events with a count; the two partner-run events have no count), MADS-run 370/9 = 41, drop 35 to 15 = 57%, Talk 60 to 70 = 17%. The "183" on slide 4 is 93+50+40 and is shown on the slide.
- One figure one value: PASS in what I read (96, 41, 59, 823, 57%, 17% stable across pages).
- Reply says if the template was not used: UNKNOWN (no reply captured).

## Defects per slide
1. Cover: default navy design, not the template; agenda lists 5 sections while the deck has 8 slides.
2. Summary slide duplicates slide 8 (findings table vs recommendations table); the title is two lines and repeats the final slide's message.
3. Column chart: crowded category labels; same data as slide 4.
4. Bar chart repeats slide 3's data.
5. Fine; social-session columns, labelled.
6. Stacked-bar value labels clipped at bar ends; legend fine.
7. Table plus text, fine; heavy.
8. Recommendations table repeats slide 2.
