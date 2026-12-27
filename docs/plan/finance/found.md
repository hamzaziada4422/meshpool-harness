# Found during the run

## The first whole case with an agent as the model (T1, 25 December)

A bakery's second line: memo of two pages, one slide, workbook, then "use 10% instead". 48 calls, 990 seconds. The files came out right; the app's own checks were the problem. Paths are under `app/`.

| # | Fault | Where | Owner |
|---|---|---|---|
| 1 | Right figures are called wrong when the workbook is in thousands and the memo is not: 17 false findings, one right answer sent back twice | `figures_match.py` `_matches` scales only down | A2 |
| 2 | "Some figures are not in your files" under a right reply: the check never saw the brief or the costs file | `honesty.py` `source_texts`, `_as_it_was` | A2 |
| 3 | "Should we buy the second line" is planned as a takeover, with a control premium | `engines/forge/gates.py` `DECISION` | S1 |
| 4 | "Some of the workbook's own checks fail" though all pass | `checks.py` `_REAL_X12` | S1 |
| 5 | A figure in the text that the chart does not plot is barred, so the amount to approve went to a footnote | rule P14 | S1 |
| 6 | The first note says "call make_deck at once" before a model exists, and names no limit; a new rate is taken for a change to the slides only | `deck_state.py`, notes | B1 |
| 7 | Right figures refused as "not in any row": only rows are compared, never columns | `series_check.py` | S1 |
| 8 | Slide repair finds faults that are not there: 350,000 beside a bar of 350 in thousands, a sentence ending "or not" is "cut off" | deck review | S1 |
| 9 | One result says "nothing overlaps", "not ready to send" and "deliver this file"; a real overlap of two labels was not seen | make_deck's answer | S1 |
| 10 | Block labels vanish from a slide; changing a title drops its colour | slide edits | S1 |
| 11 | Reading a workbook is refused after three looks, also after it was built again | `engines/forge/tools.py` near 144 | S1 |
| 12 | 74 "no unit" findings though the unit is in line 2; a source wanted beside every figure of a memo; a memo taken for a procedure | `check_workbook`, `make_document` | S1 |
| 13 | `heavy.sh` is not first come, first served | testkit | done |
