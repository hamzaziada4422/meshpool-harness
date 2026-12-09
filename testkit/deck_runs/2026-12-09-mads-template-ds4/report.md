# MADS deck, DeepSeek default via meshpool gateway, template attached. claude/template-on-integration @ 64534fab
Same setup as ds2 (temp home, MH_BUDGET_USD=0.5, no MH_DECK_WRITER_MODEL, same docx and hrc_master.pptx, case.json prompt). Run alongside a soak-0029 process (Hamza's card answer "Yes, run alongside"), so timing is less exact.

## Result: the template is applied for the first time; content is still broken
- Wall clock 463 s (7.7 min), ledger cost US$0.0615 (39 calls, 127,641 in incl. 20,480 cached, 25,002 out). Not killed. ok=true, run.json mode null.
- Path: thin path ran first (26 s) and FELL BACK to the full pipeline at 95 s: "thin deck path: 10 blocking findings left after the repair rounds, e.g. slide 2: the page's code raised an error ... ZeroDivisionError: float division by zero". Then facts meaning 21 s, storyline plan 12 s, storyline reviewers 176 s + 106 s, writing the deck as code 51 s. Research gate: "only 4 sourced figures, 68 wanted".
- Reply: "the deck has 6 slides, not the 8 asked for ... in the Harbor Ridge Capital look (its slide master, colours, fonts) ... Checks that did not fully pass: none (3347 items)". The "not the 8 asked for" is wrong (the prompt asks 6-8).

## Checks
- HRC_ layout names in slide_layouts: PASS (all 12). Fonts (serif titles), gold/teal palette, "STRICTLY CONFIDENTIAL" header, footer rule and badge, teal side border all come from the template.
- Slides use the right layout: FAIL. Every slide uses HRC_Hidden_Draft (a layout named "hidden draft"), not Cover/Title_Chart_Takeaway/KPI_Strip etc. There is no cover slide.
- Zero template slides kept and no template text: PASS (the master has 0 slides; no leftover text).
- Every slide has a body: FAIL. Slides 3, 5 and 6 are title-only (2 shapes each). 3 of 6 empty.
- Slide count 6-8: PASS (6).
- Totals vs docx: partner average 95.75 shown as "at least 96", MADS-run 41, 2.3x: correct. Total 823 over 14 counted never shown; slide 2 says "13 events with recorded attendance" (wrong; 14 counted, and its group tiles list 4+5+4 = 13, leaving the Research Competition sign-ups out). Slide 1 says "14 of 16 events carried internal newsletter coverage only" (the docx has 13 internal-only of 16: 3 external).
- Confidential mark: the template's own "STRICTLY CONFIDENTIAL" header is on every slide. The case expects none unless asked; the build cannot tell it from furniture.
- Repeated chart/table: no repeat flagged.

## layoutcheck.findings
(3, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')
(5, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')
(6, 'the page has a title and no body: add the exhibit and its supporting points, or cut the page')

## Defects per slide (render viewed)
1. Chart caption collides with the two-line title; footer source text overlaps the diamond badge. Content good: 96 vs 41, arithmetic shown.
2. Title crowds the caption; a dark banner ("13 events with recorded attendance") overlaps the three group tiles; group tiles fine, bullets and So-what box tight against each other; badge overlaps footer.
3. Title only, empty body.
4. Clustered bar chart (Industry Talk vs Board Game Night by edition), labelled; legend OK; fine apart from the caption crowding the title and the badge overlapping the footer.
5. Title only, empty body.
6. Title only, empty body; the recommendations slide has no recommendations.
All slides: footer badge overlaps the source line.
