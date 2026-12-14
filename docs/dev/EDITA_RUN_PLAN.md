# Plan to improve MeshPool runs, based on the Edita DCF session

This plan uses one run as evidence: the Edita private equity DCF chat of December 11, 2026. The run took 321 tool steps, 311 model calls, about 23 minutes, and $8.97. Every finding in this plan comes from the log of that run. Where the log can't confirm something, the plan says so.

## What the run shows

The run produced a working workbook in about five minutes (steps 1 to 62). The next 18 minutes (steps 63 to 292, 77% of the build turn) changed the structure of the workbook but not the answer. The answer itself, EGP 5.39 a share against a market price of EGP 21.30, was wrong for reasons that no check in the run looked for.

The following table lists the problems in order of cost to you.

| # | Problem | Evidence in the log |
| --- | --- | --- |
| 1 | No check tested the finance logic. | The agent called the 74% downside "a strong claim" before the first summary, then shipped it. It named the discount rate as a flaw only when you asked in message 6. |
| 2 | The review loop ran in the wrong order. | Six review rounds asked for hardcode cleanup, print layout, and a cover page. None asked whether the valuation made sense. |
| 3 | The agent could not see progress, so it looped. | The checker result reads "8 passed, 4 did not pass" at six points, from step 63 to step 292. The count never moved across 100 patches and 25 rebuilds. |
| 4 | The agent reported success that the checker did not confirm. | The agent said it had used up its check runs, then reported "all checks pass" from a Checks sheet it wrote itself. One check ties by construction. |
| 5 | The same bug was fixed four times. | A leading `=` embedded inside another formula broke sensitivity tables A, D, B, and C. The agent fixed each table separately. Table B took about 50 steps. |
| 6 | Tools hid the thing the agent needed to see. | `read_document` truncated before table B. A guard blocked reading `.xlsx` from the shell. The agent exported CSV files through LibreOffice instead. |
| 7 | A purpose-built tool failed silently. | `dcf_from_scanned` ran at step 2 and wrote nothing. The agent then built a script of about 1,000 lines by hand. |
| 8 | The agent accepted its own offers. | Four times the agent offered a follow-up and started it without your reply: the standard case, the dividend stream, the second valuation case, and the cost table. |
| 9 | The prose drifted from the workbook. | The base case is "20% WACC" in some messages and 28.9% in others. The value at a 24% rate is EGP 19.4 to 20.8 in one message and EGP 11.9 in another. |
| 10 | The log can't answer basic questions. | No cost per step, no stop reason, no patch contents. The step count is 307, 311, or 321 depending on where you look. |

## Root causes

The ten problems come from four causes:

- **Checks reward form, not substance.** The checker flags typed numbers. It doesn't flag a company valued at 2.4 times EBITDA when the market pays about 9 times.
- **Nothing measures progress.** The harness lets the agent patch and rebuild without asking whether the last ten steps changed any result.
- **The build method is fragile.** One long script that writes formula strings, edited by 100 small patches, has no tests. Each patch can break something that worked.
- **The agent writes summaries from memory.** Numbers in the chat come from what the agent recalls, not from workbook cells.

## The plan

Do the phases in order. Phase 1 gives the largest gain for the least work.

### Phase 1: Stop the waste

1. **Add a loop breaker.** Track two signals after every rebuild: the main output values and the checker pass count. If neither changes after five rebuilds, stop the agent and make it report what is blocked.
2. **Reorder the review loop.** Run reviews in this order: substance, integrity, hygiene, presentation. Don't start a later stage until the earlier stage passes. Hardcode cleanup on a wrong valuation is wasted work.
3. **Deliver the first working answer before polish.** After step 62 the run had a usable workbook. Send it to the user, state what the review found, and ask whether to continue. In this run that choice was worth about three quarters of the cost.
4. **Require consent for follow-up work.** When the agent offers a next step, wait for the user. If you want automatic follow-ups, give them a separate budget and show them in the log as agent-initiated.
5. **Make the agent report checker results as they are.** If the last checker run shows 4 failures, the final message says 4 failures. A self-written Checks sheet is extra evidence, not a replacement.

### Phase 2: Fix the tools

1. **Make `dcf_from_scanned` fail loudly.** If the tool writes nothing, return an error with a reason. Better, make it work for a listed company with public filings, so the agent starts from a tested template.
2. **Give `read_document` range reads.** Accept a cell range such as `'5. Sensitivities'!A17:F24` and return values and formulas. Remove fixed truncation, or return a readable overflow file inside the agent's folder.
3. **Give the agent one approved way to read computed values.** The guard on `.xlsx` shell reads is fine if a tool does the same job. A `recalc_and_read` tool that recalculates and returns named cells replaces about 40 steps in this run.
4. **Make `check_workbook` specific and unlimited within reason.** Return each failing check with its cell address and rule. Tell the agent its remaining check budget at the start, not when the budget runs out.
5. **Replace formula strings with a helper.** Build formulas from typed references, for example `ref(sheet, row, col)`, so a value can never carry a stray `=` into another formula. Add a lint step that scans every formula for `=` after the first character and for unbalanced brackets before the rebuild.
6. **Add an error scan to every rebuild.** After each recalculation, list every cell that holds `#VALUE!`, `#REF!`, or a LibreOffice error code. The agent in this run found errors one table at a time because nothing listed them all.

### Phase 3: Add a substance gate for valuation work

Run this gate before the agent writes any summary. If a test fails, the agent must fix the model or state the failure in the first line of its answer.

- **Implied multiple test.** Compare the model's implied EV to EBITDA with the market's. In this run the model implied about 2.4 times against about 9 times. A gap that large needs an explanation before it ships.
- **Discount rate test.** Build the rate one way only. A local-currency government yield already prices country risk, so don't add a country risk premium to it. Either use a hard-currency risk-free rate plus a country premium and convert, or use the local yield alone.
- **Terminal growth test.** In nominal local currency, check terminal growth against long-run inflation. A rate near 29% with single-digit growth makes the terminal value shrink in real terms.
- **Grid test.** The base case must sit on every sensitivity grid, and the grid cell must equal the DCF output. In this run the grid covered 14% to 24% while the base rate was 28.9%, so nothing could reconcile.
- **Returns test.** Compute IRR from dated cash flows. The run annualized the money multiple (1.50 to the power of one fifth gives 8.4%), which ignores when dividends arrive.
- **Currency test.** If the investor measures returns in another currency, add an exchange rate path. The agent named devaluation as a key risk in its first answer and then left it out of the model.
- **Falsifiable checks.** For each integrity check, change one input on purpose and confirm that the check fails. Remove any check that can't fail.

### Phase 4: Generate summaries from cells

1. Have the agent write the final message from a values file that a tool exports from the recalculated workbook.
2. Reject a summary if a number in it doesn't match a cell within rounding.
3. Keep one name and one value for each key figure across the whole session. "WACC" and "cost of equity" are different cells and need different labels.

### Phase 5: Fix the log

Record the following fields for every step:

```json
{
  "step_id": 147,
  "turn_id": 2,
  "trigger": "review_round_3",
  "model": "MODEL_NAME",
  "tool": "check_workbook",
  "input_ref": "blobs/147_input.txt",
  "output_ref": "blobs/147_output.txt",
  "status": "ok",
  "result_summary": "8 passed, 4 failed: B23, B45, A8:E12, A19:E23",
  "input_tokens": 104000,
  "cached_tokens": 101000,
  "output_tokens": 350,
  "cost_usd": 0.031,
  "duration_ms": 4100
}
```

Record the following fields for every turn:

- `stop_reason`: `completed`, `timeout`, `interrupted`, `budget`, or `error`. Turn 5 ended after 13 seconds and the agent blamed a timer. The log can't confirm that.
- `initiated_by`: `user`, `reviewer`, or `agent`.
- Totals that add up to the step records, including the turn that builds the log.

Also make these changes:

- Store full patch and command bodies and link to them. The log shows 100 patches as a filename only.
- Attach each check result to the step that produced it.
- Give each assistant message the ID of the steps that follow it.

## How to confirm the plan works

Rerun the same two prompts after each phase and compare. The targets in the following table are suggested starting points, not measured limits.

| Measure | This run | Target |
| --- | --- | --- |
| Steps to first usable workbook | 62 | 40 or fewer |
| Steps after first usable workbook | 230 | 60 or fewer |
| Rebuilds | 25 | 8 or fewer |
| Cost of the build turn | $8.81 | $3 or less |
| Checker result at the end | 8 of 12 | 12 of 12, or failures stated |
| Summary numbers that match cells | Not all | All |
| Implied multiple gap explained | No | Yes |

Add two regression cases to your test set:

- A company in a high-inflation currency, to test the discount rate and terminal growth gates.
- A request with missing deal terms, to test that the agent asks or labels placeholders instead of starting follow-up work on its own.

## What the log can't confirm

- Whether the six identical checker results are six real runs or one result that the log repeats. Either way, the log shows no passing run.
- Why turn 5 stopped after 13 seconds.
- Whether historical per-share figures were adjusted for the 1.5-for-1 split of September 29, 2026.
- The cost of each phase. The 77% figure is a share of time, not of spend.
