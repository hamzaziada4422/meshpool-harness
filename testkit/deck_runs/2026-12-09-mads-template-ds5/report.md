# MADS deck ds5, DeepSeek default via meshpool gateway, claude/template-on-integration @ 874db16f
Run alongside soak-0029 (Hamza's card answer), so timing is less exact. Template: bench-tools/testkit/masters/hrc_master.pptx (a test fixture, not the Den VC file).
## Result
- 495 s (8.2 min), ledger US$0.0658 (37 calls). ok=true, run.json mode null.
- Path: FELL BACK. Thin path ran 35 s, then "thin deck path: 1 blocking findings left after the repair rounds, e.g. slide 7: figures 16 are in no fact and the page shows no arithmetic". Full pipeline: facts 28 s, storyline 6 s, reviewers 165 s + 117 s, code writer 52 s. Research gate: "only 2 sourced figures, 68 wanted".
- Reply: "Built deck.pptx: 8 slides, in the Harbor Ridge Capital look (its slide master, colours, fonts), checked after rendering. Checks that did not fully pass: none (5591 items)". Does not mention the empty slide or layoutcheck findings; the look is named "Harbor Ridge Capital" (the fixture's name).
## Checks
- HRC_ layout names in slide_layouts: PASS. Cover on HRC_Cover (dark teal, serif title): PASS. Slides 2-8 all on HRC_Hidden_Draft (not Title_Chart_Takeaway, KPI_Strip, Disclaimer etc.). Closing slide is not on a closing layout.
- STRICTLY CONFIDENTIAL header: gone this time (it was on every slide in ds4).
- 8 slides (6-8 PASS). Empty slides: 1 of 8 (slide 4 is title-only, with a stray "A").
- Template slides kept: 0; no template text.
- Figures: the "events average" is 112/33 on slides 1-2 (title says 34), 102/27 on slide 4, and layoutcheck flags 33 vs 102 (one figure, one value: FAIL). Research Competition sign-ups (85) is counted as "externally drawn" (wrong). "14 of 16 internal-only" (docx has 13). 823 over 14 counted never shown.
## layoutcheck.findings
(6, 'the events average is 33 here but 102 on page 4: one figure, one value')
(6, "the text 'So what: do not fund a third Board Game ' sits on top of a table/chart")
(8, "the text 'Decision gate ...' sits on top of a table/chart")
(8, "the text 'What this page rests on ...' sits on top of a table/chart")
## Defects per slide (render viewed)
1. Cover on template cover layout; title says 34 while slide 2 says 33; "December 2026" faint.
2. Chart + bullets fine; averages 112 vs 33 (rest of deck uses 102/27/34).
3. Bar chart of all events, labelled, readable; text overlaps in the bullet column.
4. Title only (empty body), a stray "A".
5. Table plus bullets, good.
6. Two-bar chart cut off by the So-what bar and the bullet column; So-what on top of the chart.
7. Two-bar chart (14 vs 2) plus table, table clipped at the bottom by the So-what bar.
8. Recommendations table: "Decision gate" and "What this page rests on" text overlaps the last table row.
