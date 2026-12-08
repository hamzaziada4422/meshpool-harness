# PowerPoint and deck audit

Audit date: 8 December 2026. Tree: `main` of meshpool-harness. Scope: generating, editing and reading `.pptx`, pitch decks, investment-memo decks, charts in slides, templates, and PDF export. No product code was changed. Failing tests that reproduce the bugs are in `app/tests/test_audit_ppt_repro.py` (6 tests, all failing). Rendered pages are under `audit-artifacts/ppt/`.

This environment had no `MESHPOOL_API_KEY`, so a live model was not called. What was run:

- `python -m meshpool_harness run "make a 10-slide pitch deck…" --engine slides` (the real CLI).
- The brief gate (`make_deck` / `engines/forge/brief.py`) and the router (`meshpool_harness/router/rules.py`).
- The deterministic renderer (`engines.forge.render.render`) on a 10-slide pitch whose JSON follows the writer schema, and on a weak slide a model can emit (a 40% claim over a series that goes from 10 to 12).
- The full `engines.forge.build.build` loop with a stub client that answers every prompt in-process (44 calls, no network).
- `pages_from_workbook` on `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx`, then a render of those pages.
- `solve("edit slide 3…")` and `solve("change the title on slide 3…")` against a 5-slide user deck, with `build` replaced by a spy so the call is visible and no model runs.
- `edit_office_file` replace-text on that deck.
- LibreOffice 24.2.7 headless PDF conversion and `pdftoppm` at 100 dpi for every deck below. `python-pptx` geometry, `validate_pptx` (with `pypdfium2`), `ooxml_check`, and `engines.valuation.dcf_md.grade`.

Microsoft PowerPoint and Google Slides were not available. "Opens cleanly" below means: the zip is valid, every XML part parses, every relationship target exists, `ooxml_check` reports no cross-part errors, `python-pptx` opens the file, and LibreOffice writes a PDF with exit code 0. Schema validation against the ECMA-376 XSDs did not run: those schemas are not in the repo (`app/engines/forge/ooxml_check.py` lines 5-9).

## Summary

**Verdict: the deck engine is real and, when the slide JSON matches its schema, it can draw a consulting page (native chart, sourced table, risk matrix, closing steps) that LibreOffice opens. It is not safe for the three requests a non-expert actually types.** "Edit slide 3 of my pptx" builds a new deck. A TAM/SAM/SOM slide written the way the prompt tells the model to write it runs off the page and drops the market numbers. A sentence that says "grew 40%" is drawn next to $10m and $12m. A correct DCF market page fails the blocking tie-out check because 58.8% (an EBITDA margin) is read as a WACC. A LibreOffice run that exits 0 and writes no file crashes the investment-memo path instead of using the numbers already in the workbook.

### Top blockers

1. **PPT-01.** Editing slide 3 of a deck the user already has does not edit that slide.
2. **PPT-02.** `highlight: "SOM"` (what the writer prompt asks for) produces a numbered list that collides with the source line and never draws $14.2bn / $3.1bn / $0.42bn.
3. **PPT-03.** A takeaway that contradicts the series is still the text on the slide, and P14 passes.
4. **PPT-04.** M22 fails a correct market-check table (`58.8%` then a newline then `WACC`).
5. **PPT-05.** `pages_from_workbook` raises `FileNotFoundError` when LibreOffice exits 0 without writing the recalculated file.

## Findings

| ID | Severity | Title |
|---|---|---|
| PPT-01 | P0 | "Edit slide 3" builds a new deck, and a filename called Board is briefed as an 8-slide board presentation |
| PPT-02 | P0 | A market-sizing slide with `highlight: "SOM"` overflows the page and drops the three values |
| PPT-03 | P0 | "Revenue grew 40%" is drawn beside a series that goes from 10 to 12, and the check passes |
| PPT-04 | P0 | The blocking deck tie-out reads the next row's label as the WACC (58.8% vs 9.57%) |
| PPT-05 | P1 | LibreOffice exiting 0 with no output file crashes DCF-to-deck instead of using saved values |
| PPT-06 | P1 | "Turn this DCF into an investment memo deck" is routed to the spreadsheet engine first, and a normal xlsx produces no pages |
| PPT-07 | P1 | The build loop writes the pptx after the checks are still failing, including the wrong slide count |
| PPT-08 | P1 | The checked-in Autodesk deck says the DCF is 57.7% of the share price; the current page says 57.7% below |
| PPT-09 | P2 | The first pitch request does not build a deck, and a real DCF-plus-deck run took 40 minutes |
| PPT-10 | P2 | The writer prompt and the checkers disagree, and a missing owner is printed as "Owner to confirm" |

## PPT-01 — "Edit slide 3" builds a new deck

**Severity:** P0

**Repro**

1. Make a 5-slide `Board.pptx` whose third title is "Pipeline is behind plan" (the test does this with python-pptx).
2. `deck_followup("edit slide 3 of Board.pptx", "Board.pptx")` is `False`.
3. `solve("change the title on slide 3 of Board.pptx to Pipeline slipped two quarters", files=[Board.pptx])` calls `build` with `slides_wanted=8`. The brief it passes starts:

```text
change the title on slide 3 of Board.pptx to Pipeline slipped two quarters

Brief: density: present; 8 slides; navy theme.
```

4. Slide 3 of `Board.pptx` is unchanged. `revise_deck` on the same file returns: "Board.pptx was not built by meshpool's slides engine in this chat, so it cannot be rebuilt from its plan. Use add_slides with the same request to build the slide again in the deck's look, then remove the old slide."
5. `edit_office_file` with `replace_text` of "Keep this sentence." on that deck changed all 5 slides (measured: 5 places). The PowerPoint operations are only `replace_text` (every slide) and `set_notes`.

**Expected:** slide 3's title becomes "Pipeline slipped two quarters". Slides 1, 2, 4 and 5 stay as they were. The reply names that file.

**Actual:** a new deck is briefed at 8 slides. The user's file is not edited. The only in-place text edit is global, so a phrase that appears on every slide changes every slide.

**Evidence**

- `app/meshpool_harness/office_intent.py:327-339` — `_REVISE_ASK` lists fix, change, redo, update, and so on. The word `edit` is not in the list. Measured: `deck_followup("edit slide 3 of Board.pptx", "Board.pptx")` is `False`; the same sentence with "change the title" is `True`.
- `app/engines/forge/engine.py:1063-1079` — a named pptx is revised only when `deck_followup` is true **and** `source_run` finds a job folder with `slides.json`, `facts.json` and `storyline.json`. Otherwise `solve` falls through to `build`.
- `app/engines/forge/engine.py:388-392` — a deck this engine did not build in this chat is refused by `revise_deck`.
- `app/meshpool_harness/agent/office_mcp_server.py:1503-1526` — pptx edits are `replace_text` across every shape, and `set_notes`.
- `app/engines/forge/brief.py:97-98` and `151-170` — `recommend()` reads the request plus the attachment stems. The stem `Board` matches the board-audience rule, so density becomes `present` and the recommended length becomes 8. Measured in the brief string above.
- Failing tests: `test_edit_slide_3_is_recognised_as_a_revision`, `test_change_title_on_slide_3_does_not_build_a_new_deck`.

**Root cause**

The edit verb is missing from `_REVISE_ASK` (confirmed). Even when the follow-up detector matches, `solve` only calls `revise_deck` for a deck that already has an engine job folder in this chat (confirmed). A foreign pptx therefore goes to `build`. The brief completer then treats the filename `Board` as the audience (confirmed by the brief text). `edit_office_file` has no slide index on `replace_text` (confirmed by reading the operations and by a 5-place replace).

**Fix direction**

Treat "edit / change / fix slide N" as an edit of that slide of the named pptx, including a deck this engine did not build. For a plain title or body change, change that shape on that slide and leave the other slides alone. For a layout change, say so and rebuild that slide in place, with the old file recoverable by Undo. Do not infer audience or slide count from the filename. Add a slide-scoped text operation so "the title of slide 3" cannot hit slide 1.

**Acceptance**

- `edit slide 3 of Board.pptx` and `change the title on slide 3 of Board.pptx` leave a 5-slide file whose third title is the new sentence and whose other titles are untouched.
- The same phrase on a deck the engine built in this chat also edits slide 3, and Undo restores the previous file.
- `replace_text` with a slide number changes only that slide.
- Both tests in `test_audit_ppt_repro.py` that cover this finding pass.

## PPT-02 — Market sizing with `highlight: "SOM"` runs off the page

**Severity:** P0

**Repro**

Render one `market_sizing` slide whose tiers are TAM 14.2, SAM 3.1, SOM 0.42 ($bn) and whose `highlight` is the string `"SOM"`. That is the field the writer prompt describes: "highlight (the tier the slide is about, default the last)" at `app/engines/forge/build.py:147-150`.

**Expected:** three tiers, the dollar values and the SOM share visible, nothing past the 7.5 in edge, source line clear of the body.

**Actual:** the schema error is `'highlight' is 'SOM': use the 0-based index of a tier, largest first`. The slide is then drawn as eight numbered rows (label, name and basis of each tier). Row 8 ("Reachable in three years") sits on top of the source line and the page number. The values 14.2, 3.1 and 0.42 are not in the body. `validate_pptx` with `pypdfium2`: P1 `render_collision` ("Source: IDC Workflow" overlaps "DC Workflow Software") and P8 (Source overlaps `RowLead8` by 9.58 in × 0.31 in; Firm overlaps `RowLead8`). The pptx is still written.

![Market sizing row 8 on the source line](audit-artifacts/ppt/pitch/slide-04.png)

Geometry of that file: shape `RowLead8` bottom at 7.69 in on a 7.5 in slide. Same failure in `test_market_sizing_highlight_by_tier_name_stays_on_the_slide` (`('RowLead8', 7.69)`).

**Evidence**

- `app/engines/forge/build.py:147-150` — prompt text.
- `app/engines/forge/diagrams/sizing.py:118-120` — highlight must be an int index.
- `app/engines/forge/render.py:6161-6164` — any schema error replaces the slide with `fallback(s)` and continues.
- `app/engines/forge/compose.py:399-446` — `_rows` still places every row when the heights exceed the body. `RowLead8` is written at line 436.
- File: `audit-artifacts/ppt/pitch/pitch.pptx` slide 4, `audit-artifacts/ppt/pitch/slide-04.png`.

**Root cause**

The prompt and the checker use different types for `highlight` (confirmed). A failed schema does not skip the slide or ask for a fix; it dumps the fields as rows (confirmed). Those rows are not clipped to the slide (confirmed by the 7.69 in bottom).

**Fix direction**

Accept a tier label (`"SOM"`, `"TAM"`) as `highlight`, and keep the index form working. If the slide still cannot be drawn, do not paint an overflowing list: leave a single error the user sees and omit the slide, or draw the circles with the last tier highlighted (the default the prompt already describes). `_rows` must stop at the footer.

**Acceptance**

- `highlight: "SOM"` draws three tiers with 14.2, 3.1 and 0.42 visible, and no shape extends past the slide edge.
- `validate_pptx` P1 and P8 pass on that slide.
- `test_market_sizing_highlight_by_tier_name_stays_on_the_slide` passes.
- A deliberately broken slide does not overlap the source line.

## PPT-03 — A false growth rate is drawn, and the check passes

**Severity:** P0

**Repro**

Render a `column_trend` / line chart with categories 2024 and 2025 and values 10 and 12 ($m). Takeaway and bullet both say revenue grew 40%.

**Expected:** the slide does not say 40%. Either the chart shows 10 and 12 and the sentence says 20%, or the slide is refused.

**Actual:** the line is rejected ("a line needs >= 4 periods") and replaced by two big numbers, `$10m` / 2024 and `$12m` / 2025. Both "grew 40%" sentences are still on the slide. `validate_pptx` reports P14 **pass** for this file. The title "Customers" on the next weak slide is a topic label (P11 fail) and is still drawn.

![40% claim next to $10m and $12m](audit-artifacts/ppt/weak/slide-2.png)

**Evidence**

- Render errors recorded for `audit-artifacts/ppt/weak/weak.pptx`: `a line needs >= 4 periods; use columns for fewer`.
- Slide text contains both `Revenue grew 40% which is not what the chart shows` and `$10m` / `$12m`.
- `test_a_growth_claim_that_contradicts_the_series_is_not_drawn` fails with that text.
- P14 on the same file is `pass` (`validate_pptx` rules dict from this run). P14 does fire when a bullet cites `$88k` next to a weeks chart (pitch slide 5), so the checker looks for numbers that are not in the chart. It does not check a percent in the sentence against the change in the series.

**Root cause**

Replacing a short line with stat tiles keeps the writer's sentences (confirmed). Nothing recomputes (12-10)/10 and compares it to 40% (hypothesis for why P14 stays `pass`: the 40 does not have to equal a plotted point; only the direction of the gap was not tested here). The file is written either way.

**Fix direction**

When the only series is two numbers, compute the change and drop or rewrite a percent in the title, takeaway or bullets that disagrees by more than rounding. Do not report P14 pass on that slide. A topic title ("Customers", "Market overview") should not be the title of a delivered slide; the build already has P11 for this and still writes the file (see PPT-07).

**Acceptance**

- The series 10, 12 never appears on a slide that also contains "40%".
- `test_a_growth_claim_that_contradicts_the_series_is_not_drawn` passes.
- P14 fails, or the text is corrected, before the pptx is the file the user is given.

## PPT-04 — M22 calls 58.8% a WACC

**Severity:** P0

**Repro**

1. `pages_from_workbook` on `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx` (LibreOffice Calc installed, recalc succeeded, 11.3 s, 6 pages, 6 facts).
2. Render those pages. The market page title is `The DCF is 57.7% below the market price, and WACC explains most of the gap`.
3. The right-hand table is:

| Input | Model | Market needs |
|---|---|---|
| Revenue growth | 11.8% | 45.6% |
| EBITDA margin | 34.0% | 58.8% |
| WACC | 9.6% | 5.7% |
| Terminal growth | 3.0% | 7.5% |

4. `dcf_md.grade(workbook, deck=im.pptx)` returns M22 **fail**: `slide 6: '58.8%\nWACC' vs workbook 9.57%, 9.57%`. Score 9.0 with 1 blocking failure. The same string is the failure on the checked-in deck `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Presentation.pptx` (slide 7, score 8.7, blocking M22).

![Fresh market page, table is consistent](audit-artifacts/ppt/dcf-fresh/slide-7.png)

**Expected:** M22 passes. 58.8% is the EBITDA margin the market price needs. The WACC the market needs is 5.7%, and the model's WACC is 9.6%, which matches the workbook's 9.57% at one decimal.

**Actual:** the blocking check fails a correct table. `testkit/dcf_runs/r5/results.md` records this run as MD deck 4.55, verdict revise, blocking M22. The MD review in `testkit/dcf_runs/r5/adsk/md_review.json` tells a reader that the page "tells the client the market requires a 58.8% cost of capital".

**Evidence**

- `app/engines/valuation/dcf_md.py:575` — the WACC pattern is `(\d+(?:\.\d+)?)\s?%\s*WACC`. `\s` matches the newline `deck_text` inserts between table rows (`dcf_md.py:596-598` joins rows with `\n`).
- `deck_text` therefore contains `58.8%\nWACC` because 58.8% is the last cell of the EBITDA row and `WACC` is the first cell of the next row.
- Table cells read with python-pptx from the checked-in deck, slide 7, table `Table2`: `EBITDA margin | 34.0% | 58.8%` and `WACC | 9.6% | 5.7%`.
- Fresh render: `audit-artifacts/ppt/dcf-fresh/im.pptx`, `audit-artifacts/ppt/dcf-fresh/slide-7.png`.
- Failing test: `test_deck_ties_does_not_read_the_next_row_as_the_wacc`.

**Root cause**

The regex is applied to the whole slide text, so a percent at the end of one row plus the label of the next row is one match (confirmed). The table itself is right (confirmed on both the fresh render and the checked-in deck).

**Fix direction**

Match a percent to the label in the same row (or the same sentence), not across a newline that `deck_text` inserted. Add this table as a fixture: M22 must pass, and a slide that really says "WACC 58.8%" must still fail.

**Acceptance**

- Grading `audit-artifacts/ppt/dcf-fresh/im.pptx` against the Autodesk workbook does not mention 58.8% as a WACC.
- A one-cell fixture "WACC 58.8%" against a 9.57% workbook still fails M22.
- `test_deck_ties_does_not_read_the_next_row_as_the_wacc` passes.

## PPT-05 — A silent LibreOffice failure crashes the memo pages

**Severity:** P1

**Repro**

1. Point `MH_SOFFICE` at a script that exits 0 and writes nothing. (The real LibreOffice 24.2 did this before `libreoffice-calc` was installed: `soffice --headless --convert-to "xlsx:Calc MS Excel 2007 XML"` printed `Error: source file could not be loaded` and exited 0. The output directory stayed empty. A one-cell workbook failed the same way. After `libreoffice-calc` was installed, the same command wrote the file.)
2. Call `pages_from_workbook` on the Autodesk workbook.

**Expected:** the pages are built from the values already stored in the workbook, and the reply says the fresh recalculation did not run, with the reason. That is what `finance_pages._recalc` documents (`app/engines/forge/finance_pages.py:21-33`).

**Actual:** `FileNotFoundError: .../Autodesk_DCF_Valuation.xlsx` from `openpyxl` inside `recalc_values`. No pages are returned. `test_soffice_that_exits_zero_without_a_file_does_not_crash_the_dcf_pages` fails with that message.

**Evidence**

- `app/engines/sheets/qa.py:53-57` — after a zero exit code the function returns `str(dest)` even when `dest` does not exist.
- `app/engines/sheets/qa.py:60-64` — `recalc_values` opens that path inside a `TemporaryDirectory`, so the missing file is the crash.
- `app/engines/sheets/qa.py:74-84` — `values_or_why` catches `RunFailed`, `TimeoutExpired`, and an unavailable LibreOffice. It does not catch `FileNotFoundError`.
- With Calc installed, the same workbook returns 6 pages (see PPT-04). The crash is the missing-output path, not the workbook.

**Root cause**

Exit code 0 is treated as "the xlsx is there" (confirmed). The documented fallback never runs for this failure (confirmed).

**Fix direction**

If the converted file is missing or LibreOffice's stderr says the source could not be loaded, raise `RunFailed` (or return the `(None, why)` pair `values_or_why` already understands). `pages_from_workbook` then uses `data_only` cached values and records the check as not run. Add a test with a soffice stand-in that exits 0.

**Acceptance**

- The stand-in soffice produces pages, and the answer says the recalculation did not run.
- A real Calc conversion still refreshes the cached values.
- `test_soffice_that_exits_zero_without_a_file_does_not_crash_the_dcf_pages` passes.

## PPT-06 — "Turn this DCF into a deck" goes to the spreadsheet engine, and a normal workbook yields no pages

**Severity:** P1

**Repro**

`decide("turn this DCF into an investment memo deck", [Autodesk_DCF_Valuation.xlsx])` returns `['sheets', 'slides']` at confidence 0.75. The same phrase with no file also returns `['sheets', 'slides']`. `decide("make a 10-slide pitch deck")` returns `['slides']` at 0.99.

`finance_workbook` on the Autodesk file returns that path (it has names such as `dcf_per_share`). `finance_workbook` on a workbook whose DCF sheet is ordinary cells (Revenue, EBITDA, WACC, value per share) and no defined names returns `None`.

**Expected:** a request whose deliverable is a deck, and whose input is already an xlsx, builds the deck from that workbook. It does not rebuild the spreadsheet unless the user asked for a new model. A DCF that is just a sheet of figures still produces a memo, or the user is told in one sentence which labels the file needs.

**Actual:** the word `dcf` scores as a spreadsheet deliverable (`app/meshpool_harness/router/rules.py:26-27`, weight 3.0), so the chain is sheets then slides. Pages are produced only when the workbook carries the sheets engine's defined names (`app/engines/forge/finance_pages.py:1048-1063`). A user's own DCF is invisible to `pages_from_workbook`, and the narrative then depends on a model call. This audit had no model key, so that second step was not run; the router result and the `None` from `finance_workbook` were.

**Root cause**

`dcf` is listed with `spreadsheet` and `xlsx` as a sheets output word (confirmed). `finance_workbook` requires a specific set of defined names (confirmed). Both are independent: fixing only the router still leaves a normal xlsx with no pages.

**Fix direction**

If the user asked for a deck and attached an xlsx, do not put `sheets` in front unless they also asked for a new workbook. Teach `pages_from_workbook` to read a simple DCF layout (a value per share, a WACC, a forecast block) or to say which names are missing, in the reply, without calling the model to invent them.

**Acceptance**

- "Turn this DCF into an investment memo deck" with an attached xlsx routes to `slides` only.
- The Autodesk workbook still produces the six computed pages, with the market title in PPT-04.
- A workbook that has Revenue, WACC and a value per share and no defined names either produces those three figures on a slide or returns a one-line explanation. It does not call the model to fill the gap.

## PPT-07 — A deck that fails its checks is still the file the user gets

**Severity:** P1

**Repro**

`build()` on a Northwind pitch brief, `slides_wanted=10`, stub client, `research=False`, reviewers off (`MH_PERSONAS=0`). The stub returns a cover plus bar slides and, for every content slide, the same ARR chart (4.2, 7.1, 11.8, 18.4). That is a stand-in for a model that does not fix a slide when asked.

**Expected:** 10 slides, or a refused build that does not hand over a pptx. A slide whose title is "The reachable market is $420m" does not show an ARR column chart with an empty side panel.

**Actual:** 114.8 s, 44 model calls, **9 slides**. Final rules still `fail` for P12, P13, P14, P15, P16, P20 and P29. `content_failed` is empty. The pptx is written. Unresolved counts by slide: 4:7, 5:7, 7:8, 8:10, 9:8, 6:9, 3:6. In this environment the first pass also reported P0 and P1 `not_run` until `pypdfium2` was installed (`not_checked`: "how the slides look when drawn" / "pypdfium2 is not installed"). `pypdfium2` is in `app/requirements.txt`; a checkout that skipped it will tell the user the look was not checked, which is the right message, and will still deliver the file.

![Title says $420m market, chart is ARR, side panel almost empty](audit-artifacts/ppt/build/slide-4.png)

The chart numbers are the stub's numbers, so the mismatch was put there on purpose. The engine's part is that three repair rounds plus a quality-gate round left P14 and P20 failing and still saved `deck.pptx`.

**Evidence**

- `app/engines/forge/build.py:1-8` — failures are written to `qa.json` and the answer. The pptx is still the return value (`build.py:4186`).
- `app/engines/forge/engine.py:1183-1186` — the chat says the checks did not fully pass and points at `qa.json`. The artifact list is the pptx.
- Run log: 9 slides, rules as above, 44 calls, 114.8 s. File: `audit-artifacts/ppt/build/deck.pptx`.

**Root cause**

The loop stops after a fixed number of rounds and saves whatever was drawn (confirmed by the round list: round 0, 1, 2, layout, gate0, gate1, closeout0, all with P16 fail). There is no gate that withholds the file when the slide count is wrong or a title contradicts its chart.

**Fix direction**

If P16 fails (asked 10, got 9) or a slide's title figure is not in its chart, do not present that pptx as the result. Say which slides failed, in the chat, in plain sentences, and leave the previous file in place on an edit. Keep writing `qa.json` for the agent. Cap the repair calls so a stub that ignores feedback cannot spend 44 calls.

**Acceptance**

- A 10-slide request that produces 9 slides is not returned as `ok` with that pptx as the only artifact.
- The $420m title over an ARR chart is not in a delivered file.
- A schema-correct 10-slide render (the pitch in PPT sample review) still returns a pptx.

## PPT-08 — The checked-in Autodesk deck states the discount as a share of price

**Severity:** P1

**Repro**

Open `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Presentation.pptx` slide 7 (also `audit-artifacts/ppt/shipped-r5/slide-7.png`). Title, read with python-pptx:

`The DCF value is 57.7% of the market price, and WACC explains most of the gap`

The table on the same slide says DCF value per share 100.65, market price 237.82, gap (57.7%). 100.65 / 237.82 = 42.3% of the price. 57.7% is the discount, which is what the table's "(57.7%)" says.

Current `market_check_page` (`app/engines/forge/finance_pages.py:977-980`) titles the same page `The DCF is 57.7% below the market price, and WACC explains most of the gap`. That title was rendered in this audit (`audit-artifacts/ppt/dcf-fresh/slide-7.png`). The second clause ("and WACC explains most of the gap") is the same sentence the current function appends when `mc_driver` is set.

Slide 2 of the checked-in deck (`audit-artifacts/ppt/shipped-r5/slide-2.png`):

- Title text contains a vertical tab: `No single assumption justifies \x0bthe USD $237.82 market price` (`engine.py:847` says titles break lines with a vertical tab). LibreOffice drew a normal wrap. `docread.extract` keeps the `\x0b` character.
- The title and the footnote say `USD $237.82` (the currency mark twice).
- The reverse-DCF table columns are Assumption, Modelled, Most defensible? The required values (45.6% growth, 58.8% margin, 5.7% WACC, 7.5% terminal growth) are not on this slide. They are on slide 7. The slide argues that no assumption can justify the price and does not show the required number.

Slide 3 (`audit-artifacts/ppt/shipped-r5/slide-3.png`) is the unlevered-free-cash-flow table. The title matches the page `pages_from_workbook` builds today (`Unlevered free cash flow of $2,000m to $1,558m…`). The title is 23 words (P11 fail, limit 15) and wraps to two lines. The figures in the table are present. P15 says this slide looks like slide 2.

**Expected:** the title uses "below" (or "42% of the price"), one currency mark, and the reverse-DCF slide shows the required value next to each assumption.

**Actual:** the checked-in deck says "of the market price". The fresh deterministic page says "below".

**Root cause**

Hypothesis, not confirmed: something in that run rewrote the first clause of the fixed title and left the driver clause. `repair_claims` skips slides it recognises as computed (`engine.py:704-708`), and `replan_deck` keeps a fixed slide's title (`build.py:3788-3790`). No function in the current tree emits the words "of the market price". The false title is in the file that was checked in; the function that builds the page today does not emit it. The doubled `USD $` and the missing "required" column are on the model-written reverse-DCF slide (slide 2), not on the computed market page.

The vertical tab is intentional line breaking (`engine.py:847`). Whether Google Slides shows a box for `\x0b` was not tested.

**Fix direction**

After the deck is drawn, compare a "N% of the price" title with value-per-share / market-price from the workbook and reject it when N is the gap rather than the ratio. Strip a doubled currency (`USD $`, `$ USD`). On a reverse-DCF slide, the required column is the point of the slide; do not ship the slide without it. Keep the vertical tab only if the target apps treat it as a line break; otherwise use a second paragraph.

**Acceptance**

- Re-rendering the Autodesk workbook's computed pages keeps the "below" title (already true) and M22 passes (PPT-04).
- A title "57.7% of the market price" next to 100.65 and 237.82 is reported as wrong before the file is returned.
- Slide text does not contain `USD $`.

## PPT-09 — What a non-expert actually hits, and how long it takes

**Severity:** P2

**Repro**

1. CLI, no key: `python -m meshpool_harness run "make a 10-slide pitch deck for investors…" --engine slides`. Exit 1 in 0.3 s. stderr: `error: no API key. Put MESHPOOL_API_KEY=... in <config path>`. No folder was created. The message names the file. This part is clear.
2. `make_deck("make a 10-slide pitch deck for investors")` does not build. It returns `BRIEF NEEDED` with two questions: density (recommended `present`, because the word investors matches the audience list) and look (recommended `navy`). `complete()` for a headless run appends `Brief: density: present; navy theme.` The slide count is already in the sentence, so it is not asked again.
3. The recorded Autodesk job (`testkit/dcf_runs/r5/results.md`) took 2402 s and $1.641 of build spend. That figure covers the workbook and the deck, not a pitch alone. The MD deck score was 4.55, verdict revise. The stub `build()` in this audit, with answers returned instantly, still took 114.8 s and 44 calls before any network.

**Expected:** the first message either builds a deck with the recommended density and theme, or asks the two questions in one step and says that the build then takes a model call per slide. A missing key stays the 0.3 s error.

**Actual:** the app tool asks and does not build; the CLI path fills the brief and would call the model. Nothing in the BRIEF NEEDED text tells the user the build is dozens of model calls. The only timed full deck in the repo for this area is the 40-minute Autodesk run, and the deck was marked revise.

**Evidence**

- CLI stderr captured above. `app/meshpool_harness/cli.py:99-100`.
- `app/meshpool_harness/agent/office_mcp_server.py:276-278` and `app/engines/forge/brief.py:177-204`, `243-253`.
- `testkit/dcf_runs/r5/results.md` line 3.
- This audit's stub build: 44 calls, 114.8 s, 9 slides (PPT-07).

**Root cause**

Two entry points settle the brief differently (confirmed). The cost and the time are a property of the repair loop (PPT-07), not of the brief questions.

**Fix direction**

One path: ask at most those questions, then build, and tell the user when a check did not run. Show a progress line that counts slides drawn, not internal call counts. Keep the missing-key error as it is.

**Acceptance**

- A pitch request with the audience and the count in the sentence produces a pptx without a second hidden brief rewrite.
- The reply states the slide count that was asked and the slide count in the file.
- The missing-key CLI still exits in under a second with the config path.

## PPT-10 — Prompt, checks, and "Owner to confirm"

**Severity:** P2

**Repro**

- Pitch slide 5 (weeks chart: 6, 22, 14) fails P14 because the bullets say `$88k` and `210`. Those numbers are not on the chart. The writer prompt tells the model to put supporting numbers in the bullets (`build.py` archetype guide, exhibit_argument / bar_takeaway). The same prompt says a figure the chart does not plot should move. The checker and the "put numbers in the bullets" instruction fire on the same slide.
- Pitch slide 10 prints `Owner to confirm` on the third step. The JSON for that step had an action and a detail and no owner. `render.py:4100-4103` fills `Owner to confirm` when any step has an owner and this one does not. `grounded.py:11` documents that. A reader can take it as an open action item the model invented.
- Pitch slide 2 (executive summary) was given three metrics (`$18.4m`, `124%`, `$25m`). They are not drawn. `render.py:5138-5142` drops the metrics panel when the values already appear in the points. The page is sparse and has no source line (P13 fail: "data slide without a source line"). The decision bar and the three claims match the JSON.

**Expected:** a bullet that adds a fact the chart does not plot is allowed when it carries a source, or the prompt stops asking for it. A step with no owner leaves the owner cell blank. A summary either shows the metrics or does not claim they were part of the slide.

**Actual:** P14 fails the sourced side facts; the owner cell says "Owner to confirm"; the metrics are omitted and P13 then flags the summary.

**Evidence**

- `audit-artifacts/ppt/pitch/slide-05.png`, `slide-10.png`, `slide-02.png`.
- `app/engines/forge/render.py:4100-4103`, `5138-5142`.
- P14 messages on the pitch: slide 5 `$88k, 210`; slide 7 `$25m, 1.2, $1.4m, $6.2m`.

**Root cause**

The prompt, the drop-metrics rule and P14 were written as separate rules (confirmed by the line citations). They were not run together on one pitch before this audit.

**Fix direction**

Decide one rule: side-panel facts with a source are allowed, and P14 only flags a number that describes the charted series and disagrees with it (PPT-03). Leave an owner cell empty when the step has no owner. If metrics are dropped because they repeat the points, do not also fail the slide for having no source line when the points carry `prov`.

**Acceptance**

- The pitch JSON in this audit renders with P14 pass on slides 5 and 7, P13 not failing slide 2 solely because the metrics were suppressed, and slide 10's third step has an empty owner cell.
- A percent that contradicts its series still fails (PPT-03).

## Sample-output quality review

Files and pages are in `audit-artifacts/ppt/`. LibreOffice wrote a PDF for each (exit 0, stderr only `Warning: failed to launch javaldx`). `ooxml_check` on pitch, weak, build and the checked-in Autodesk deck: `ok` true, 0 cross-part errors. Every XML part parsed. Every relationship target existed. Theme fonts include Segoe UI (`app/engines/forge/template.py:24`). Google Slides will substitute that face. That substitution was not opened and checked.

### Pitch rendered from schema-correct JSON (`audit-artifacts/ppt/pitch/`)

| Slide | What a reader sees | Numbers |
|---|---|---|
| 1 Cover | Navy field, white title, date December 2026, accent bar. Confidential line is readable on the navy. | $25m and $40m match the title that was passed in. |
| 2 Summary | Three numbered claims and a decision bar. Lots of empty page. No source line. Metrics panel not drawn (PPT-10). | Claims match the JSON ($18.4m, 56%, 78%, $25m, 124%, $1.4m). |
| 3 ARR columns | Native chart, labels 4.2, 7.1, 11.8, 18.4, source line, takeaway. This is the page that looks like a finished deck. | Series values read back from the chart part: 4.2, 7.1, 11.8, 18.4. |
| 4 Market | Broken. See PPT-02. | 3.1 and 0.42 are absent from the body. |
| 5 Weeks | Bar chart 6 / 22 / 14. P14 flags the side facts (PPT-10). | Chart series is 6, 22, 14. |
| 6 Comps table | Real table, Northwind row highlighted, source line, takeaway. Readable, aligned, one family of type. | 56%, 124%, 78% match the JSON. Rule of 40 cell is `71` with no percent sign; the peers' growth cells have percent signs. Inconsistent unit on that column. |
| 7 Exhibit | Chart repeated from slide 3 beside three cards. P14 flags $25m, 1.2, $1.4m, $6.2m because they are not the chart series. | Chart series matches slide 3. |
| 8 Three steps | Process plus three stats. Fits. | 94%, 2.4, $88k match the JSON. |
| 9 Risk | 2×3 matrix. "Hiring implementers" is in the high/high cell, in white on blue. The other three risks sit where the JSON put them. No legend for blue vs grey. | No invented scores beyond the high/medium/low that were passed in. |
| 10 Close | Three steps, owners and dates for the first two. Third cell says "Owner to confirm" (PPT-10). | $25m, 15 January 2027, $10.3m, $18.4m, $28.7m match the JSON. Those last three were typed into the JSON for this audit; they were not checked against a workbook. |

P13 fails every pitch slide for "no provenance map". The JSON carried `prov` ids and source lines; there was no `provenance.json` beside a hand render. That failure is the missing sidecar, not missing source text on slides 3, 5, 6, 8, 9 and 10. Slide 2 really has no source line.

### Weak model output (`audit-artifacts/ppt/weak/`)

Slide 1 title is "Market overview" (no verb) plus the confidential line. Slide 2 is PPT-03. Slide 3 title is "Customers" and the body is the ranks 1..8 as a list, because the renderer refused a bar of ranks (`the values are ranks 1..n, not quantities`). The list is on the slide.

### Stub build (`audit-artifacts/ppt/build/`)

Nine slides. Content slides share one ARR chart. Slide 4's title talks about a $420m market while the chart is ARR and the panel is almost empty (picture above). This is the repair loop failing to withhold the file (PPT-07), not the renderer inventing the chart: the stub returned that chart for every content slide.

### DCF pages from the current engine (`audit-artifacts/ppt/dcf-fresh/`)

Six computed pages plus a cover, rendered with no model. Slide 7 (market) is the clean page: title says "below", both tables match the workbook, source line present, nothing overlaps. Empty rows at the bottom of the right table are leftover space, not overlapping text. M22 still fails it (PPT-04). Other titles produced this run:

- Unlevered free cash flow of $2,000m to $1,558m a year… EBITDA margin 34.0% to 32.0%
- A 9.6% WACC: 9.8% cost of equity on a relevered beta of 1.08
- The exit multiple values the business 140% above the Gordon growth method
- The DCF puts the shares at $100.65 at a 9.6% WACC
- Value per share runs $86.88-$121.81 across WACC and growth

### Checked-in Autodesk deck from the 8 December run (`audit-artifacts/ppt/shipped-r5/`)

Seven slides. Slide 7's table is the same correct market table; the title says "of the market price" (PPT-08). Slide 2 doubles `USD $` and omits the required-value column. Slide 3 is a dense forecast table that matches the current FCF page title; the title is 23 words. `docread.extract` reads the deck (10,954 characters) including notes. The xlsx extract is 200,077 characters and starts with the Cover sheet, so a model that only sees a truncated brief (`engine.py` `_brief` cuts each file at 20,000 characters) does not see the later sheets. That truncation was not re-tested against a live model.

### Sample deck, no model (`audit-artifacts/ppt/sample/`)

`brand.sample_deck({"name": "Northwind"})` wrote 3 slides with no errors: a cover, a revenue chart ("grew 18%"), and a nine-row options table. Illustrative figures, labelled as such in the source text of the sample spec (`brand.py` sample slides). Useful as a theme preview. It is not a user pitch.

### Charts, templates, PDF

- Charts that survive are native chart parts (editable series). The pitch chart series round-trip through python-pptx. A two-point line and a rank chart are replaced by text (PPT-03).
- Templates: company look is `engines/forge/brand.py` (learn from an attached pptx, or Settings > Company). Style packs are `engines/forge/styles.py`. The built-in think-cell library is `app/engines/forge/data/slide-library/` and is excluded from the Apache licence (README and OWNER_ACTIONS). This audit did not copy any of it into `audit-artifacts/`.
- PDF: `meshpool_harness.office_guard.convert(pitch.pptx, "pdf")` wrote `audit-artifacts/ppt/pitch/pitch.pdf` with an empty error string. The same conversion via `/usr/bin/soffice` produced the PDFs next to the PNGs.
- Skills that point at decks: `app/defaults/skills/deck-from-document/SKILL.md` (call `make_deck`), `deck-polish-review`, `office-edit-helpers` (grid, `add_chart`, `add_table`, then `check_deck`), `finance-buy-side-deal-analysis` (10-14 slides plus the model), `sales-create-an-asset`, `briefing-interview`. There is no separate PowerPoint skill. The implementation is `app/engines/forge/` plus `app/engines/slides/engine.py` (a one-line forwarder) and the office tools in `office_mcp_server.py` (`make_deck`, `add_slides`, `revise_slides`, `edit_office_file`, `convert_document`, `add_chart`, `add_table`).

## Recommended fix order

1. **PPT-01** — edit slide 3 in place. This is the request that currently does something else.
2. **PPT-02** — accept `highlight: "SOM"` and stop drawing rows past the footer.
3. **PPT-03** — do not draw a percent that contradicts the series.
4. **PPT-04** — fix the M22 regex so a correct memo can pass.
5. **PPT-05** — treat a missing LibreOffice output as a failed recalc, then use cached values.
6. **PPT-06** — a deck request with an xlsx attached stays on the slides engine; a plain DCF still yields pages or a clear gap.
7. **PPT-07** — do not return a pptx whose slide count is wrong or whose title fights its chart.
8. **PPT-08** — reject "N% of the price" when N is the discount; drop `USD $`; keep the required column on a reverse-DCF slide.
9. **PPT-09 and PPT-10** — one brief path, and align P14 with side-panel facts.

After 1-4, re-run `python -m pytest -q -p no:cacheprovider tests/test_audit_ppt_repro.py` from `app/`. All six tests should pass. Then re-render the pitch JSON and the Autodesk pages, convert with LibreOffice, and confirm slide 4 of the pitch and slide 7 of the memo against the pictures in this folder.

## Owner-only items

- A live-model replay of "make a 10-slide pitch deck", "turn this DCF into an investment memo deck", and "edit slide 3" needs `MESHPOOL_API_KEY` on a machine that also has the bundled LibreOffice. This audit did not spend that.
- Open `audit-artifacts/ppt/pitch/pitch.pptx`, `audit-artifacts/ppt/dcf-fresh/im.pptx` and `testkit/dcf_runs/r5/adsk/Autodesk_DCF_Presentation.pptx` in desktop PowerPoint and in Google Slides. Confirm the vertical tab in the Autodesk slide 2 title, the Segoe UI substitution, and that no repair dialog appears. This environment only had LibreOffice.
- ECMA-376 schemas stay out of the repo on purpose (`ooxml_check.py` lines 5-9, Ecma copyright). P0 schema remains `not_run` until someone runs `python -m engines.forge.ooxml_check --install-schemas` where those files are allowed.
- The think-cell slide library decision is already in `OWNER_ACTIONS.md` ("Slide library licensing"). Nothing in this audit copied that folder.
- The deck remeasure in `OWNER_ACTIONS.md` ("P2 remeasure") is still the owner's run; this audit did not repeat it and did not change README numbers.
