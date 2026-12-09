# PLAN_TO_10

Plan only. This file does not change product code. It tells a coding agent how to take meshpool from the 0.0.30 evidence rating (overall 5.0/10) to 10/10 in every area, without breaking what already works.

Tree this plan was checked against: integration branch `claude/project-thread-omtykf` at `58b2c3c2` (2026-12-09). That commit is ahead of the owner's named base `d03b37bf`. `d03b37bf` is an ancestor. `__version__` in `app/meshpool_harness/__init__.py` is still `0.0.29`. Commit messages on this branch say 0.0.30. Do not bump the version except in the release package in milestone 3.

Words: write meshpool in lowercase. No em dashes in user-facing copy. Estimates below are estimates of change size, not calendar time. S means a few files and existing tests. M means a new path plus tests, still no live model. L means the acceptance needs a live model run. Owner means only Hamza, or a real Mac or Windows machine, can close it.

Overall rating rule: the overall number is the lowest area, not the average. A milestone ships only when every area meets that milestone's floor.

---

## Kickoff prompt (paste this to start milestone 1)

```
You are executing milestone 1 of PLAN_TO_10.md in the meshpool-harness repo. Read that file first and follow it. Do not invent a different sequence.

Repo: the integration branch claude/project-thread-omtykf. Base your branch on origin/claude/project-thread-omtykf at 58b2c3c2 or a later descendant of it. One work package per branch and pull request. Name branches so they do not collide with cursor/plan-to-10-3368.

Start with WP-A0, then WP-A1, then WP-A2. After A1 has landed on the integration branch, WP-A3, WP-A4 and WP-A5 may run in parallel. WP-A6 starts only after A1, because both edit app/meshpool_harness/web.py.

Before and after every package, run the regression gate in section 4. Paste the before and after numbers in the PR. Never delete or weaken a test to make it pass. Never mark a package done without the test or artifact named in its acceptance. If a fix needs an owner decision from section 8, stop and flag it. Do not guess.

Do not touch app/engines/forge/data/slide-library/. Do not add a search API key prompt, a local server, or an AGPL dependency to the shipped app. Do not edit the MD reviewer prompt. Do not bump __version__. Write meshpool in lowercase.

Milestone 1 is done when WP-A0 through WP-A6 are green on their acceptance tests, the eval harness from WP-A3 has written a baseline JSON, and every owner flag in those packages is written down instead of silently decided. Do not start milestone 2 in the same pull request.
```

---

## 1. What 10/10 means

Each line says the bar, how it is measured, and who can measure it. Agent means a coding agent with this repo and pytest. Hamza means a person who can open the primary source or accept a client deliverable. Mac means a real Apple computer running the built app, not Chromium in CI. Windows means a real Windows machine. Code signing and notarization, on Apple and on Windows, are out of this plan. They are not part of any 10/10 bar, and an unsigned build does not lower a rating.

A rating of 7, 9, or 10 uses the same definition. The milestone floors in section 5 say which part of the bar is required at each step. Do not award 10 for a unit test that only covers part of the bar.

### Stability and cut-offs

10/10:

- Profile output caps hold: Claude at least 32,000, every other profile at least 16,384. A reply is cut only when the provider refuses a larger cap, and the chat says it was cut. Measured by `app/tests/test_output_limit_cutoffs.py` plus one recorded live call on the release model that returns more than 8,192 tokens (Agent for the unit test, Hamza for the live call).
- Zero unexplained process exits in an 8 hour soak on a real Mac: three chats at once, a real model stream, one deck build and one DCF build. Every exit writes a reason to `runs/logs/incidents.jsonl` (user quit, idle watchdog, stall, crash, or a named exception). An exit with no reason fails the soak. Measured by the script in WP-C1. Mac plus Hamza. Agents may prepare the script and the unit test that each quit path writes a reason.
- Scroll on that Mac, on a thread of at least 500 messages titled the way the owner reproduced it (the synthetic title in `testkit/synth_long_session.py` is "HANDOFF"): `jumps_back` is 0 and `content_jumps_over_30px` is 0 in `testkit/wk_longchat.py`, and frame p95 is under 16.7 ms during a real model stream (about 60 fps). A mock stream does not count. If the machine cannot reach 16.7 ms, report the number and stop. Do not lower the bar.

7/10 for this area: caps and the quit-reason test are green, and no new cutoff is introduced. The soak and the real-stream frame time are not required yet.

9/10: a 2 hour Mac soak with a real stream has zero unexplained exits, and frame p95 is reported from that stream.

### Research and search

Hard rule, already the product rule: a user never enters a search API key and never runs a server. Research works after install. Optional keys stay in Settings, off, and are never shown in onboarding.

10/10:

- `testkit/research_truth.json` has at least 40 items. Every `verified` field is a date plus the person or the primary-source quote, not empty and not "from model memory". Scoring refuses an empty `verified`.
- On a home network Mac, no search keys set, no meshpool search server required: at least 38 of 40 items match within the file's tolerance (0.6% money, 0.15 points on a percent), and at least 95% of the 40 answers cite two independent sources. Measured by `testkit/research_bench.py --truth`. Hamza runs it. An agent may run the mocked tests.
- Parallel and Exa are not on the default path unless Hamza has a license that covers client volume. The default path still returns answers when those two are off.
- World Bank and IMF null payloads do not crash. Crore, lakh, and million in a table heading are read in that unit. A full-year question prefers the full-year statement. These are the commits named in section 2.
- The meshpool gateway search client exists, talks to a mock in CI, and stays off until `https://llm.meshpool.ai/v1/search` answers a health probe. The server itself is Owner. 10/10 does not wait on the server if the keyless bar above is met. If the keyless bar is missed, the area stays at 9 until the server exists. Do not shrink the question set to make the percent pass.

7/10: Parallel and Exa off by default, null-payload and unit tests green, the 14 current truth items have `verified` filled by a person, and the bench has been run once on a home network with the misses listed. A miss may be a wrong key. A person edits the key. The app is not blamed until the key is checked.

9/10: 14/14 on the verified keys, plus the 26 questions in `research_bench.py` QUESTIONS have keys and pass, two sources each, no user search key.

### Files and downloads

10/10:

- `app/tests/golden/test_golden_file_delivery.py` (11) and `app/tests/test_file_delivery_ui.py` (3) stay green.
- On a real Mac: Save to Downloads shows the system permission once, the file lands in Downloads, Show reveals it, a file that was not written never gets a success card, and a broken xlsx is not described as the finished model. Measured by the checklist in WP-B5, filled in by Hamza with the app version and the date. The Playwright test that mocks the macOS error string does not count as this run.

7/10: the 11 + 3 tests stay green, and the checklist exists. The Mac run is the 9.

9/10: the Mac checklist passes once.

### UI

10/10:

- The Chromium audit (`testkit/polish_audit.js`) still reports no horizontal overflow, no clipped text, no overlap, on the sizes it already walks.
- The same checklist, run in the real Mac WKWebView, passes: no load flash, the onboarding logo stays put while fields scroll, a long thread does not jump (same numbers as Stability), Plex Sans italic and latin-ext render for a name like Łódź, and an old WebKit shows the "update Safari" message from `app/meshpool_harness/ui/index.html`.
- M31 through M43 stay covered by `app/tests/test_ui_audit_m31_m43.py`. Agents do not delete those tests.

7/10: Chromium audit and the M31-M43 tests green. WKWebView is not claimed.

9/10: Hamza has run the WK checklist once and every failure either is fixed and re-run, or is written down as an owner decision.

### Decks

10/10, on the locked gate in section 6:

- Six fixed briefs. For each brief, on the anchored scale (published reference work is 8), every one of the six MD dimensions is at least 9. The six dimensions are accuracy, consistency, sourcing, rigour, honesty, polish (`app/engines/review/personas.py`, target `deck`).
- Three reviewer runs, temperature 0 where the API allows it. The standard deviation of each dimension across the three runs is at most 0.4.
- Hamza marks every case send, not revise.
- No hard-rule failure is handed over as the finished file. The file the user gets is not named as a draft and does not contain a sentence the chart contradicts.
- "Edit slide 3" of a deck meshpool did not build changes that slide only, including a body edit, and Undo restores the previous file.
- The reviewer prompt hash is the one frozen in WP-A3. A higher score with a different prompt does not count.

7/10: raw score (calibration off, `MH_REVIEW_CALIBRATION=0`) at least 7 on every dimension, on all six briefs, stdev at most 0.5, Hamza sends at least 4 of 6.

9/10: anchored overall at least 8, no dimension under 8, Hamza sends all six, no hard-rule failure shipped.

### DCF and Excel

10/10, same gate, workbook dimensions: correctness, consistency, content, defensibility, storytelling, look_feel.

- Six fixed cases in section 6. Anchored, every dimension at least 9, stdev at most 0.4, Hamza sends all six.
- A US public company with a known ticker builds an xlsx from SEC company facts, or asks one question under 800 characters that a person can answer. The reply contains no tool name (`dcf_from_scanned`, `make_spreadsheet`, `revenue_build`).
- Developed-market inputs are used for the United States. Gordon and the exit multiple are within the band the cover calls ready, or the cover says not ready, `dcf_md.grade` has `passed` false, and the chat does not call it done.
- These builder functions are reached by a plain-language recipe, not only by model-written Python: `three_statement`, `dcf_from_statements`, `dcf_block`, `capital_allocation`, `lbo`, `comps_table`, `football_field`, `merger`, `precedents_table`, `valuation_summary`, `diluted_shares`. Each has a test that calls `pipeline.applies` or the tool and asserts the function ran, with the model client stubbed.
- Formula edits that break a formula say so. A sensitivity ask writes a sensitivity table.

7/10: the recipe tests and the audit repro file are green (including the Harbor test, assertion unchanged), a US fixture builds with no live network, and one recorded model run of the six cases exists with raw floor 7.

9/10: anchored floor 8, Hamza sends all six, the recorded run is on the release model after the late fixes, not an older transcript.

### Install and first run

10/10:

- On a clean Mac account: install the arm64 dmg and the Intel dmg from the release build, paste a key or run `meshpool shadow --sample`, send one message, produce one file. On a clean Windows account: the same with `Meshpool-Setup.exe`. The log is stored with the version and the date.
- `install.ps1` on that Windows machine: a failed install exits non-zero, a good install reports ready from the config file setup writes, and the README `irm` line with `MESHPOOL_APP=1` installs the app.
- The download page only offers builds that have this pass.
- Signing and notarization are not in this bar. Do not withhold a point because the build is unsigned.

7/10: unit tests in `app/tests/test_install_firstrun_audit.py` are green, and Hamza has recorded one Mac dmg launch and one Windows `install.ps1` run from a release build. This container cannot build the installer. Do not treat a missing local build as a failure of the script. Do not treat a green unit test as the recorded run.

9/10: the clean-account script above has been walked once on Mac and once on Windows, and the README install steps match that run.

### Spend, pricing, privacy

10/10:

- Default task cap is $5. Typing 0 means no limit. Blank, bad, and negative values stay at $5. The call that would cross the cap is refused before it is sent. `/grade` shares the task cap. The cap is on Plan and billing and is found by searching budget. Tests named in section 2 stay green.
- Savings show a loss when the gateway card is above the published lab list. Cache prices that the lab did not publish are not invented. The report says which dollars are measured, which are estimated, and which cache rate is unpublished.
- Local scrub matches the tests: empty `MH_SCRUB_PERSONAL` hides email, phone, SSN, card, and home paths on the wire. Mode 2 hides SSN and card only. Mode 0 is off.
- `docs/DATA.md` gateway rows (retention, zero data retention, EU region, PII masking per key) are either confirmed facts or the sentence "not offered". "(to be confirmed)" is gone. Hamza writes the facts. Agents do not invent them.
- DeepSeek peak hours: the number the user sees is either the off-peak list with the words "peak is about double" on that same line, or the doubled peak price, and the choice is the one Hamza confirms in section 8. Tests do not depend on the wall clock. Inject the timestamp.

7/10: the local tests stay green and the DATA.md rows still say to be confirmed, with the app not claiming gateway masking it does not have.

9/10: Hamza has confirmed the four gateway rows, or marked them not offered, and the DeepSeek peak choice is confirmed.

### Overall

10/10: every area above is 10, and a person who is not a developer can install, ask for a deck and a DCF from the fixed set, and get files Hamza would send. 7 and 9 use the same minimum rule.

---

## 2. Verified baseline

Checked 2026-12-09 on `58b2c3c2`. "Verified" means the code or a test run on this tree. "Not re-run" means the suite exists and was read, and pytest was not executed for it here. The full suite is 757 test files and 8,503 `def test_` functions. It was not run here. `soffice` was not on PATH in this container.

### What the branch actually contains

| Commit the owner named | On `58b2c3c2`? |
|---|---|
| `d03b37bf` integration base | Yes, ancestor |
| `eac0560e` main, 0.0.29 | Yes, `origin/main` is still this commit |
| `8698fb88` search trail sources | Yes, merged |
| `a58a60a7` null World Bank/IMF, crore and lakh | Yes, merged |
| `231f7ce5` onboarding logo | Yes, merged |
| `d7597af4` file delivery | Yes, merged. `origin/claude/project-thread-efozxi` is this commit |

Still not on `58b2c3c2`, and still the tips of those branches:

- `origin/claude/project-thread-vcu4vy` at `6bdbe68c`, three commits ahead: `c6cee6f6` (full-year question prefers the annual statement), `387bf970` (bare table figures use the heading's scale; skip a page about another company in the group), `6bdbe68c` (a bare table cell inherits the unit of its heading). Diff vs HEAD: `app/meshpool_harness/web.py`, `app/tests/test_web_store.py`, `testkit/research_bench.py` (111 insertions). `git merge-tree` on this date showed `web.py` changed on both sides and produced no conflict markers. Re-check. Do not assume it stays clean.
- `origin/claude/project-thread-vr2k2z` at `c156f002`, one commit ahead: `app/meshpool_harness/ui/memory.js`, `#memAdd` class from `btn primary` to `btn`. No overlap with HEAD on this date.

No `trace/` or `project-files/trace/` directory is in this tree.

### Pytest run on this tree

```
cd app && MH_ALLOW_SYSTEM_SOFFICE=1 python3 -m pytest -q -p no:cacheprovider -rs \
  tests/test_audit_dcf_excel_repro.py tests/test_audit_ppt_repro.py
```

Result: 11 passed, 1 failed, 2.80s.

Failed: `test_a_dcf_whose_terminal_values_differ_by_more_than_half_does_not_pass_the_rubric`. `audit_samples/dcf/Harbor_Tools_DCF.xlsx` item M19 status is `review`. The assertion on line 130 of `app/tests/test_audit_dcf_excel_repro.py` requires `fail`. The six deck repro tests passed. The other five DCF repro tests passed.

The owner's truth-bench 11/14 was not re-run. `testkit/research_truth.json` has 14 items. The file's `_about` says every value came from the compiling model's memory and was not checked against the primary source. Every `verified` is `""`. `app/tests/test_web_store.py` expects `verified` to be empty. That test locks the current honesty of the file. When a person fills `verified`, update that assertion to expect non-empty. Do not fill `verified` from a model.

### Area notes

Stability, owner 6.5. Verified: `app/meshpool_harness/core/client.py` replaces a default `max_tokens` of 8192 with the profile cap. `app/profiles/claude.yaml` is 32000. Other profiles read are 16384. `test_output_limit_cutoffs.py` asserts those floors (not re-run here). `testkit/wk_motion.py` streams from `testkit/mock_llm_long.py`, not a provider. No soak test exists. The idle quit in `app/meshpool_harness/ui/server.py` is disabled when the native window is up (`test_desktop_watchdog.py`). That is one known false quit, not a proof of the owner's random shutdowns. "HANDOFF" is a session title in `testkit/synth_long_session.py`, not a UI mode. Scroll pinning lives in `app/meshpool_harness/ui/app.js`. Cause of random shutdowns: not verified.

Research, owner 5.5. Verified in `app/meshpool_harness/web.py`: default chain is optional user APIs (Brave, Tavily, Serper, SearXNG, only if that key is set), then keyless tiers Parallel, Exa, then You.com + Tavily keyless + Context.dev, then ddgs + Bing + Yahoo, then Brave page + DuckDuckGo + Mojeek, then Mwmbl, then Wikipedia only if `MH_WIKIPEDIA=1`. The comment at the Wikipedia skip says an encyclopedia anyone can edit is not a source. Leave that default. Disk cache and a persisted breaker are in `app/meshpool_harness/web_store.py`: search default 24 h, pages 7 d, rest steps 5 min, 30 min, 6 h, hard failures include an empty answer, SEC 8/s, Wikipedia 4/s, arXiv 1 per 3 s. Those limiters are in-process. `trafilatura` is in `app/requirements.txt` and used from `web.py`. `docs/dev/search-gateway-spec.md` is still a proposal. There is no `_meshpool_search`. The 2026-12-09 research recommendation is stale on the cache and on trafilatura. It is still right that the gateway is unbuilt, that Mojeek is in the default tier, and that Parallel and Exa must not be the volume plan. No license text for Parallel or Exa is in the repo. The owner's "not licensed for client volume" is an owner constraint, not a line of code. `web.deep_research` already searches 20 results, keeps one link per publisher, and closes on two independent publishers. Do not import another research framework.

Files, owner 6.0. Verified by reading tests: 11 golden delivery tests, 3 Playwright tests. The Playwright download test mocks the macOS error string. No Mac run is in the tree. Golden totals under `app/tests/golden/`: file delivery 11, excel 8, documents 7, dcf 4, corpus 7, capture 2, smoke 1.

UI, owner 5.5. Logo sticky is `231f7ce5`, with `test_ui_boot_polish.py::test_onboarding_logo_stays_put_when_the_fields_scroll` (not re-run). M31-M43 have source-pattern tests in `test_ui_audit_m31_m43.py`. The file says the live pass was Playwright. That is Chromium, not WKWebView. Old WebKit message is in `index.html`, test `test_boot_old_webkit.py`. `testkit/ui_budget.json` and `testkit/ui_lint.py` cap UI file size. The 120-screen Chromium audit was not re-run here.

Decks, owner 4.5. The six PPT repro tests passed on this tree (verified by the pytest above). `HARD_RULES` in `app/engines/forge/engine.py` is only P16 (slide count) and P14 (text vs chart). Other check failures can still be the file the user gets. `app/engines/forge/render.py` still emits "Owner to confirm" when the owner is empty. `replace_text` on a pptx is still all slides. Recorded blind scores in the tree, not re-scored here: `testkit/dcf_runs/r5` deck about 4.55, workbook about 5.8. `docs/stack/reviewer-calibration.md`: a public Goldman board book scores about 5.7 raw with the MD reviewer. The product then adds 2.3 and, with calibration on, blockers do not by themselves stop sign-off. That is why a raw 5.5 can look like a pass. The owner's gate of 7 on all six dimensions was not met by any score found in the tree.

DCF and Excel, owner 4.5. Verified: `app/engines/sheets/pipeline.py` `applies` returns `three_statement`, `lbo`, `comps`, or `capital_allocation`. `b4ba34c0` is in this history. `recipe_threestatement.py` calls `three_statement`, `dcf_from_statements`, `alerts`, `scenario_summary`. `recipe_deal.py` calls `lbo`, `football_field`, `comps_table`. `scanned.py` calls `dcf_block` and `football_field`. US filings go through `_sec_statements` in `app/meshpool_harness/agent/office_mcp_server.py`. Blank country is not forced to Egypt (`filings.locate` no longer uses `or "EG"`). `dcf_md.grade` sets `passed` only when blocking is 0, score is at least 8.5, and `terminal_split` is false. The Harbor sample still fails the repro test, so M47 is not fully closed. `SPEC_ASK` is still in `office_mcp_server.py` for the scanned-report path. Do not delete the Egypt and Gulf path.

These builder functions are called from `app/engines/sheets/engine.py` prompt text and from tests, and are not selected by `pipeline.applies`: `merger`, `precedents_table`, `valuation_summary`, `diluted_shares`. `recipe_deal.applies` explicitly skips merger and accretion wording. A user who asks for a merger model still depends on the model writing Python. That is the open part of the earlier "libraries only reachable via model-written code" finding. The three-statement recipe closed only that one phrase.

`developed_market()` in `app/engines/valuation/derive.py` skips Emerging Markets rows for a developed country. The checked-in Harbor workbook was built before that and still carries the old labels. Trust a rebuilt file, not that xlsx, for M46.

No completed release-model DCF run after the late fixes was found as a recorded green result. Do not treat r5 or r9 transcripts as that run.

Install, owner 5.0. Verified by reading: `install.sh` and `install.ps1` exist. README states the terminal install cannot recalculate Excel or render decks. This container did not build an installer. `install.ps1` was not executed. `app/tests/test_install_firstrun_audit.py` has 28 tests (not re-run). The 5.0 is for those missing real-installer runs. Signing and notarization are ignored and do not hold this rating down.

Spend, owner 6.5. Verified in code: `DEFAULT_BUDGET_USD = 5.0` in `app/meshpool_harness/core/usage.py`. `MH_BUDGET_USD` default `"5"` in `config.py` and `app/defaults/meshpool.config`. Only an explicit 0 is unlimited. Peak hours set `peak_hour` on the record and the summary says peak is about double. The stored cost stays the off-peak list (`usage.py` around the `peak_hour` assignment). `MH_SCRUB_PERSONAL` empty or 1 scrubs email, phone, SSN, card, and paths (`core/wire.py`, `redact.py`). Mode 2 is SSN and card only. `OWNER_ACTIONS.md` still says the empty default hides only SSN and card and that emails stay readable. The code and the tests disagree with that paragraph. Gateway masking in `docs/DATA.md` is still "(to be confirmed)". `MH_GATEWAY_PRICING_INFO` defaults off. Test file sizes, not re-run: `test_audit_spend_pricing_fixes.py` 34, `test_audit_spend_round2.py` 13, `test_audit_repro.py` 11.

CI, verified by reading `.github/workflows/tests.yml`: a pull request runs `pr-fast` only (Python 3.12, `pytest -m fast`, no LibreOffice, no Chromium). Push to main and a hand dispatch run the full Linux suite on 3.10, 3.11, and 3.12, then `packaging/ci_skips.py`, which fails the job if a skip says LibreOffice, Chromium, Playwright, jsonschema, prompt_toolkit, or ptyprocess is missing. `windows-full` is six shards, `continue-on-error: true`, so a red shard does not fail the workflow. The release evidence the owner still wants (full suites green on 3.10, 3.11, 3.12, zero disallowed skips, plus a real installer) is not in this tree as a recorded green run. `app/tests/fast_tests.txt` lists 101 files. `docs/plan/ci_local.sh` is the local copy of the Linux job and points at `~/.venvs/meshpool/bin/python`, which may not exist. Do not treat pr-fast as the full suite.

### M01-M64

Status is from reading this tree. Tests named exist. Most of those tests were not executed here, except the DCF and PPT repro files. No finding was found regressed against the audit's intent. M18's code is stricter than `OWNER_ACTIONS.md`. That is a documentation conflict, not a silent regression of the scrub.

| ID | Status | Evidence |
|---|---|---|
| M01 | partial | `meshpool shadow` is the keyless report. A live model still needs a key. Sign-in flag `MH_MESHPOOL_SIGNIN` defaults off. |
| M02 | closed | `meshpool shadow` is the shadow-eval command. There is no separate `shadow-eval` verb. |
| M03 | closed | Setup offers "Another API key". Test `test_cli_setup_offers_another_providers_key`. |
| M04 | closed | Folder step is step 2. Tests `test_web_onboarding_opens_the_folder_step_it_counts`, `test_folder_step_aria_label_is_a_real_attribute`. |
| M05 | closed | Default $5. Only explicit 0 is unlimited. Blank and bad values stay $5. |
| M06 | closed | `reserve()` refuses before the call. `/grade` shares the task. |
| M07 | closed | Sub-cent amounts are not printed as $0.00. A zero price does not turn the cap off. |
| M08 | closed | Cap is on Plan and billing and is searchable. |
| M09 | closed | Unpublished cache is not invented as input/10. |
| M10 | closed | A loss versus list is shown. The "below provider list prices" claim is not the copy. |
| M11 | closed | `saved_vs_list` does not store a gain when cache rates are unpublished and the bill is higher. |
| M12 | closed | List rows exist for models the audit named, including claude-fable-5 and gpt-5.4. |
| M13 | closed | Hyphen and dot model ids share a price. |
| M14 | partial | 1 hour cache writes are not priced as 5 minute writes. Peak is labelled. The stored number stays off-peak. |
| M15 | closed | Reports name measured, estimated, unpublished cache, and peak. |
| M16 | closed | Sub-cent receipts keep digits. |
| M17 | closed | `check --live` against a closed port fails without the long recovery wait. |
| M18 | partial | Local scrub on by default for the full set. Gateway masking open. OWNER_ACTIONS text is stale. |
| M19 | closed | Missing ensurepip is not reported as missing Python. |
| M20 | closed | Linux without GTK or Qt uses the browser window and says so. |
| M21 | closed | `install.ps1` reads the config setup writes. Test `test_install_ps1_ready_reads_the_file_setup_writes`. Not executed on Windows. |
| M22 | closed | README documents `MESHPOOL_APP` for `irm`. A failed install is not success. |
| M23 | partial | Old app is kept until pip succeeds. `MESHPOOL_SRC` exists. The bundled Windows Python URL is still x86_64. |
| M24 | closed | Linux launcher moves the old data folder to the CLI one. |
| M25 | closed | README has the Linux unpack steps. `install.sh --app` on Linux points at the tar.gz. |
| M26 | closed | README and both installers say the terminal install cannot check Excel or decks. |
| M27 | closed | Speech check does not tell the user to pip-install a package that is already there. |
| M28 | closed | `meshpool uninstall` is a real command and keeps data. |
| M29 | closed | Cap docs are $5. README and COST.md are guarded so both do not claim the Office-7 headline as current. |
| M30 | closed | User-visible installer strings say meshpool in lowercase. File names stay `Meshpool.dmg`. |
| M31 | closed | Starters do not send with a missing file. Tests in `test_ui_audit_m31_m43.py`. |
| M32 | closed | Sample card is two steps and does not bill on the first click. |
| M33 | closed | A DCF ask does not present an unrelated Word file as the result. |
| M34 | closed | A saved non-meshpool key is not "No key yet". |
| M35 | closed | Sidebar refreshes after the key is saved. |
| M36 | closed | Approval note is not clipped by the old field. Copy is plain. |
| M37 | closed | "Not checked" can be opened to the reason. |
| M38 | closed | Sidebar collapses in the band the test names (the test says 761 to 900 px, not only 768). |
| M39 | closed | First plugins screen is a short list, not the raw directory. |
| M40 | closed | `meshpool doctor` names a missing key. |
| M41 | closed | Permissions page does not show a raw path or "Dangerously skip". |
| M42 | closed | The resize handle sits in a region landmark. |
| M43 | closed | A stopped reply gets a retry line. |
| M44 | closed for the US path | SEC company facts build, or one short question. Offline repro passed in the pytest above. `SPEC_ASK` remains for the scanned path. |
| M45 | closed | Empty country does not search egx.com.eg. Repro passed. |
| M46 | partial | Code skips EM rows for a developed market. The Harbor xlsx on disk is still the old EM build. |
| M47 | partial | `passed` requires no terminal split. Harbor repro still fails because M19 is `review`, not `fail`. |
| M48 | closed | `pipeline.applies` returns `three_statement`. Recipe calls the builders. |
| M49 | closed | Actual-year income statement is filled. Repro passed. |
| M50 | closed | Deleting a row a formula uses is reported. Repro passed. |
| M51 | closed | `add_sensitivity` exists. Tests in `test_office_edit_sensitivity.py` (not re-run). |
| M52 | closed | Equity bridge includes other non-current liabilities. Repro passed. |
| M53 | closed | Dividends since year end default to 0 until answered. Test in `test_market_check.py` (not re-run). |
| M54 | partial | Discount clocks are in the sheet. The user-facing gap sentence does not always say mid-year. |
| M55 | partial | "edit slide 3" is a revision. Title edits of a foreign deck work. Repro passed. Body `replace_text` is still every slide. |
| M56 | closed | `highlight: "SOM"` stays on the slide. Repro passed. |
| M57 | closed | A growth claim that contradicts the series is not drawn. Repro passed. |
| M58 | closed | WACC tie-out does not read the next row. Repro passed. |
| M59 | closed | soffice exit 0 with no file does not crash the DCF pages. Repro passed. |
| M60 | closed | An attached xlsx plus a deck ask routes to slides. Test in `test_deck_finance_audit.py` (not re-run). |
| M61 | partial | Only P14 and P16 force a draft name. |
| M62 | partial | New renders say "below", not "of the market price". The old r5 pptx may still say the old sentence. The gate rejects the bad phrasing. |
| M63 | partial | `make_deck` still asks for a brief when the ask is ambiguous. That is intended. A one-line pitch still does not build on the first tool call. |
| M64 | partial | "Owner to confirm" is still drawn. The playbook says an MD rejects it. The renderer does not. |

---

## 3. Gaps, ranked

Ranked by how much they change what a client feels, then by how much they move the overall rating. The overall rating cannot pass 4.5 until decks and DCF move, and cannot pass 5 until install moves.

1. Decks and DCF do not clear a blind MD floor of 7. Unit tests for the old P0 bugs pass. The client still gets a file a reviewer scores near 5. This is the overall rating.
2. The MD gate can be gamed. Calibration adds 2.3 and ignores blockers. A prompt tweak can move the number without a better file. Lock the gate before any prompt work.
3. Four finance builders are still model-written Python: merger, precedents, valuation summary, diluted share count. A three-statement ask is on a recipe. A merger ask is not.
4. Harbor M19 is `review`, so the one test that stops a split terminal value from passing is red. Fix the file or the reader. Do not change the assertion.
5. Research on the default path calls Parallel and Exa, which the owner says are not licensed for client volume. Truth keys are unverified, so 11/14 cannot be trusted.
6. Random quits and the HANDOFF scroll are not reproduced and have no reason code. The Mac the owner uses is the only place this becomes a 7 or a 10.
7. No real installer acceptance is recorded. `install.ps1` is tested as text, not on Windows. Signing is not part of this gap.
8. Gateway privacy rows are unconfirmed. The app must not imply masking it cannot show.
9. File save and the WKWebView look have no real Mac run. CI is Chromium.
10. Slide body edit is still global. "Owner to confirm" is still printed. Hard rules are only two of the check ids.
11. Mojeek is still in the default search tier. A datacenter check on 2026-12-09 saw a JavaScript captcha. Re-check before deleting the function. Default it off.
12. Gateway search is a spec. Needed only if the keyless truth bench misses the 10/10 bar.
13. Windows Python in the installer is x86_64 only. Out of the 10/10 bar if the download page does not offer ARM.
14. `OWNER_ACTIONS.md` scrub paragraph disagrees with the code. Fix the doc after Hamza confirms. Do not loosen the scrub to match the stale paragraph.
15. `__version__` is 0.0.29 while this branch is treated as 0.0.30. Bump only when a milestone is the thing you ship.

Already in good shape, do not rebuild: disk search cache, page cache, persisted breaker, SEC/Wikipedia/arXiv polite limits, trafilatura, deep-research publisher loop, $5 cap, local scrub, three-statement recipe, US SEC DCF path, deck P0 repros M56 M57 M58 M59, file-delivery tests, onboarding logo test.

---

## 4. Guardrails

### What must keep passing

Every package, before and after:

```
cd app
python -m ruff check --isolated --select F821,F811,F841,F401,E722 meshpool_harness engines
python -m ruff check
cd ..
python testkit/ui_lint.py
python testkit/flags_doc.py --check
cd app
python -m pytest -q -p no:cacheprovider -m fast -n auto tests
```

If `pytest-xdist` is missing, drop `-n auto`. If ruff is missing, install it. Do not skip the fast tests.

Office, deck, DCF, or file packages also run:

```
cd app
python -m pytest -q -p no:cacheprovider -rs \
  tests/test_audit_ppt_repro.py \
  tests/test_audit_dcf_excel_repro.py \
  tests/test_audit_dcf_excel_extra.py \
  tests/test_deck_edit_intent.py \
  tests/test_deck_claims_sizing.py \
  tests/test_deck_finance_audit.py \
  tests/test_deck_unsourced_figures.py \
  tests/test_recipe_threestatement.py \
  tests/test_recipe_threestatement_dcf.py \
  tests/test_dcf_md.py \
  tests/test_office_edit_formulas.py \
  tests/test_office_edit_sensitivity.py \
  tests/test_file_delivery_ui.py \
  tests/golden
```

Research packages also run `tests/test_search_chain.py`, `tests/test_web_store.py`, `tests/test_research_pack.py`.

Spend packages also run `tests/test_audit_spend_pricing_fixes.py`, `tests/test_audit_spend_round2.py`, `tests/test_audit_repro.py`, `tests/test_audit_finance_grok_repro.py`.

Install packages also run `tests/test_install_firstrun_audit.py`.

UI and stability packages also run `tests/test_ui_audit_m31_m43.py`, `tests/test_ui_boot_polish.py`, `tests/test_boot_old_webkit.py`, `tests/test_desktop_watchdog.py`, `tests/test_output_limit_cutoffs.py`.

A milestone that claims 7 or above also needs the Linux full suite on 3.10, 3.11, and 3.12, then `python packaging/ci_skips.py` on the junit xml, exit 0. That is `.github/workflows/tests.yml` job `pytest`, or `docs/plan/ci_local.sh` if the venv path in that script exists. pr-fast is not this run. If LibreOffice or Chromium is missing, the gate exits 2 and the package is not done. Do not set a skip to hide that.

WP-A0 adds `testkit/regression_gate.sh` that runs the shared block plus an argument for the area (`office`, `research`, `spend`, `install`, `ui`). Exit 0 pass, exit 1 test failure, exit 2 missing tool. The script prints the pytest summary line. It does not edit code.

### Pending branches

- All new work branches from the integration branch, after WP-A1 if that merge has landed.
- WP-A1 merges `origin/claude/project-thread-vcu4vy` and `origin/claude/project-thread-vr2k2z` into a branch off the integration tip. Do not push those two branches. Do not rebase them. Do not force-push the integration branch.
- If `web.py` conflicts, keep both: HEAD's null-payload and crore parsing, and the branch's annual preference, heading scale, and other-company skip. Then run `tests/test_web_store.py`. If a test asserts `#memAdd` is `btn primary`, stop. Do not delete it.
- Later packages that also need `web.py` wait until A1 is on the integration branch, then branch again. Do not develop A6 on a stale base.
- One package per pull request. Do not mix a deck prompt change with a search change.

### Flags and rollback

- New flags default to the safe side: `MH_PARALLEL_EXA` default `0`, `MH_MOJEEK` default `0`, gateway search client off until a health probe succeeds.
- Do not flip `MH_REVIEW_CALIBRATION`, `MH_SHEETS_PIPELINE`, `MH_WIKIPEDIA`, or `MH_SCRUB_PERSONAL` defaults in milestone 1.
- Rollback is reverting that package's branch. Cache tables in `web.sqlite` are additive. Do not rename columns. A new build must open an old cache file.
- Do not migrate or delete user chats.

### Release evidence that is still owed

Record, in the milestone PR, links or attached logs for:

- Full Linux pytest on 3.10, 3.11, 3.12, `ci_skips.py` exit 0, zero skips that name LibreOffice or Chromium.
- The Mac installer checklist and the Windows `install.ps1` checklist, once they exist.
- The eval JSON from section 6, raw and anchored, with the prompt hash.

Until those logs exist, the rating does not move.

---

## 5. Work packages

Dependency order. S, M, L, Owner are estimates.

### Milestone 1, from 5 to 7

Ship rule: every area at least 7, except where the floor in section 1 says a Mac or a model run is the 7. Those stay open until the Owner line is done. Agents land the code and stop. A release at 7 is allowed while the gateway rows are still unconfirmed, and the MD floor is raw 7 rather than anchored 9. Signing is not a reason to hold the release.

**WP-A0. Regression gate script.** Goal: one command agents run before and after. Files: `testkit/regression_gate.sh` only. Acceptance: the script exits 0 on the fast tests on a machine with pytest, and exits 2 with a printed reason when LibreOffice is missing and the area is `office`. No product code. Risk: low. Effort: S. Do this first.

**WP-A1. Take the leftover branch tips.** Goal: the three research commits and the memory-button commit are on the integration line. Files: `app/meshpool_harness/web.py`, `app/tests/test_web_store.py`, `testkit/research_bench.py`, `app/meshpool_harness/ui/memory.js`. Acceptance: `tests/test_web_store.py` green, including the new tests those commits add. `#memAdd` is `btn`, not `btn primary`. Gate before and after. Risk: `web.py` merge. Effort: S. Blocks WP-A6.

**WP-A2. Harbor terminal split.** Goal: the existing repro passes with the assertion unchanged. Files: `audit_samples/dcf/Harbor_Tools_DCF.xlsx`, and `app/engines/valuation/dcf_md.py` only if M19 returns `review` when the two terminal values are unreadable or more than half apart. Acceptance: `test_a_dcf_whose_terminal_values_differ_by_more_than_half_does_not_pass_the_rubric` passes. Autodesk stays `passed` false. If rebuilding the xlsx changes a number another test pins, update that expected number with the new measured value and say so in the PR. Do not accept `review` as a pass. Risk: the sample is an audit artifact. Effort: S. Can run beside A3, A4, A5 after A0.

**WP-A3. Lock the eval.** Goal: a harness that scores decks and workbooks without letting the builder edit the reviewer. Files: new `testkit/md_gate/` (case list, frozen prompt text copied from `personas.py`, hash file, runner, baseline output). No change to reviewer wording. Acceptance: the runner writes JSON with raw scores, anchored scores, per-dimension stdev, and the prompt hash. On today's tree it must not report sign-off. Running it twice on the same fixture with temperature 0 is the noise check. If no model key is available, the runner exits 0 on the fixture path and writes `blocked: no key` for the live path, and the package is still allowed to merge. It is not allowed to claim a score. Risk: copying the prompt. The copy is frozen. Later edits to `personas.py` that change the hash fail a test. Effort: M. This lands before any deck or DCF prompt edit.

**WP-A4. Deck honesty.** Goal: a failed hard check is not the file the user is told is done, a body edit hits one slide, and "Owner to confirm" is not printed. Files: `app/engines/forge/engine.py` (`HARD_RULES`, `mark_draft`), `app/meshpool_harness/agent/office_mcp_server.py` (pptx `replace_text`), `app/engines/forge/render.py` (the owner line), tests under `app/tests/test_deck_finance_audit.py` and `test_audit_ppt_repro.py`. Read `validate_pptx.py` and `critics.CONTENT_BLOCKERS` and add every rule those files already treat as blocking. Do not invent rule ids. Acceptance: a new test builds a deck that fails one of the newly listed rules and asserts the path ends in `(DRAFT, failed checks).pptx` and the reply does not say it is ready. A new test replaces text on slide 3 only. A new test renders a next-steps slide with no owner and asserts the words "Owner to confirm" are absent, and that the user is asked who owns the step. Existing repros stay green. If a golden deck flips to draft, stop and flag. Do not drop the rule. Risk: more drafts. That is the point. Effort: M.

**WP-A5. Wire the four remaining builders.** Goal: plain language hits `merger`, `precedents_table`, `valuation_summary`, and `diluted_shares` without the model writing Python. Files: `app/engines/sheets/pipeline.py`, `recipe_deal.py` or a new recipe module next to it, `app/tests/test_recipe_threestatement.py` as the pattern. Acceptance: one test per phrase (`merger model`, `precedent transactions`, `valuation summary`, `diluted share count`) with a stub client. `pipeline.applies` returns a recipe name. The builder function is called. The Egypt and Gulf scanned DCF path still works. `three_statement` still wins for a three-statement ask. A US ticker fixture still does not return `SPEC_ASK`. Risk: order of `applies`. Run the recipe tests. Effort: M.

**WP-A6. Search defaults, after A1.** Goal: Parallel and Exa off unless `MH_PARALLEL_EXA=1`. Mojeek off unless `MH_MOJEEK=1`. No key prompt. Files: `app/meshpool_harness/web.py`, `app/meshpool_harness/config.py`, `docs/dev/FLAGS.md` (via the flags doc test), `app/tests/test_search_chain.py`, `app/tests/test_web_store.py`. Acceptance: with the flags unset, a test asserts Parallel, Exa, and Mojeek are not called. With `MH_PARALLEL_EXA=1`, Parallel and Exa are tried and still need no user key. Existing tests that a hosted failure falls through to the scrapers stay. If a test's purpose is "Parallel is the quality default", stop and flag. Do not delete the fall-through tests. Add the direct-API case the research note asked for: scrapers mocked to fail, a SEC or World Bank fixture still returns rows, and the error text does not contain "key". Update `docs/dev/search-gateway-spec.md` so it describes Parallel and Exa as they are, off by default. Do not build the server. Risk: search quality drops for users who were getting Parallel results. The flag turns them back on. Effort: M.

Milestone 1 owner stops, not code: Hamza confirms section 8 items D1, D2, D3, D4 before anyone turns Parallel back on or changes the scrub. The 7-floor model runs for decks and DCF wait on milestone 2, because they need the locked harness and a key. Install stays 5 until the recorded runs in WP-C3's checklist exist. Do not write "milestone 1 shipped" until the PR list and the gate logs are attached.

### Milestone 2, from 7 to 9

Start only after A0-A6 are on the integration branch. The eval prompt hash from A3 is frozen.

**WP-B1. Truth keys.** Goal: a person checks each `source_hint` and fills `verified`. Files: `testkit/research_truth.json`, the assertion in `test_web_store.py` that expects empty `verified`, `testkit/research_bench.py` so it skips or fails an empty `verified` instead of scoring it. Acceptance: 14 items have non-empty `verified` written by a person. An agent may fetch the primary source and propose the number. Hamza, or the person who opened the filing, sets `verified`. Do not copy the model's memory into `verified`. Effort: Owner for the tick, S for the script.

**WP-B2. Home-network bench.** Goal: one run of `--truth` from a residential network, no search keys. Acceptance: a JSON file checked in under `testkit/research_runs/<date>/` with per-item pass or miss and the engine that answered. Misses become either a key correction (person) or a code fix (agent) with a regression test that uses a saved fixture, not a live call in CI. Target for this milestone: 14/14 after key corrections. Effort: Owner to run, M to fix misses.

**WP-B3. Gateway search client, dark.** Goal: `_meshpool_search` as in `docs/dev/search-gateway-spec.md`, mock in `testkit/`, flag off until a health probe works. Files: `web.py`, tests, mock. No server code in this repo if the gateway lives elsewhere. Do not add Jina. Section 8 D5. Acceptance: mock returns rows, 402 and 429 rest the provider, no token means the client is skipped, default install does not call the host. Effort: M.

**WP-B4. DCF fixed cases, raw floor 7.** Goal: the six cases in section 6 build, rubric `passed` is true only when the rules say so, and a live run on the release model is saved. Files: fixtures under `testkit/md_gate/cases/`, builders only where a case misses for a reason a test can name. Acceptance: harness JSON, raw min dimension >= 7, prompt hash unchanged. If the score is under 7, fix the file (sources, ties, developed-market beta, bridge), re-run, and show before and after. Do not edit the reviewer prompt. If there is no key, stop and flag. Effort: L.

**WP-B5. Deck fixed cases, raw floor 7.** Same rule as B4 for the six deck briefs. Also: edit-slide-3 and DCF-to-deck are two of the six, so they are scored, not only unit-tested. Effort: L.

**WP-B6. Mac file checklist.** Goal: a one-page script `testkit/mac_file_delivery.md` Hamza follows. Agents do not mark it passed. If he reports a failure, one package fixes that failure and he re-runs. Effort: S to write, Owner to run.

**WP-B7. WK checklist.** Goal: `testkit/mac_wk_checklist.md` covering logo, load flash, long-thread scroll, italic and latin-ext, old WebKit message. Same rule: Owner runs it. Effort: S plus Owner.

**WP-B8. Quit reasons.** Goal: every path that ends the process writes one reason. Files: `app/meshpool_harness/ui/server.py`, `app/meshpool_harness/incidents.py`, `app/tests/test_desktop_watchdog.py`. Do not re-enable the idle quit for the native window. Acceptance: a test forces each known path and reads the reason. Unknown quits stay unknown until the soak. Effort: M.

Milestone 2 owner stops: B1 tick, B2 run, B4 and B5 keys, B6 and B7 Mac passes, and D6 peak choice. Anchored floor 8 is the 9 for decks and DCF and needs Hamza's send marks.

### Milestone 3, from 9 to 10

**WP-C1. Mac soak.** Script `testkit/mac_soak.md`: 8 hours, three chats, real model, one deck, one DCF, then print incidents. Pass: zero lines without a reason, and no crash reason. Owner.

**WP-C2. Real-stream frames.** Run `testkit/wk_motion.py` against the real app, not `mock_llm_long.py`. Record p95. Pass: under 16.7 ms and the scroll counters at 0. If over, report and stop. Owner.

**WP-C3. Real installer, once.** The release workflow builds the dmgs and the exe. Agents do not build the installer in this container, and they do not add signing or notarization. Pass: Hamza runs the clean-account script (install, shadow sample, one message, one file) on Mac arm64, Mac Intel, and Windows, and runs `install.ps1` success and failure on Windows. Store the log with the version and the date. Bump `__version__` in this package only, together with `packaging/release-notes.md`. Owner. Do not follow `OWNER_ACTIONS.md` items 1 to 6.

**WP-C4. Windows full suite as a required check.** Today `windows-full` has `continue-on-error: true`. Add a required job, or remove that flag, only after a dispatch is green. Do not make main red in order to look strict. Flag the workflow edit. Effort: S once the suite is green, Owner to start the dispatch.

**WP-C5. Truth 40.** Add 26 items only after the first 14 are verified. Same `verified` rule. Home-network pass: at least 38/40 and 95% with two sources. If the keyless path misses, stop at 9 and hand the gateway server to Hamza. Do not shrink the set.

**WP-C6. Anchored 9.** Re-run the locked harness. Prompt hash matches A3. Anchored dimension min >= 9, stdev <= 0.4, Hamza sends all 12 cases. A score of 9 with a new prompt hash is a fail.

**WP-C7. DATA.md.** Hamza replaces the four "(to be confirmed)" rows. Agents edit the file only with his sentences.

**WP-C8. Release log.** One page in the milestone PR: area, floor required, number measured, who measured, artifact path. Overall is the minimum. If any area is under 10, the release is not 10.

---

## 6. Evaluation design

The current sign-off is not the release gate. `personas.BAR` is overall 8 and floor 7. `personas.passes` adds the calibration offset (MD +2.3, partner +3.2) and does not fail sign-off on blockers when calibration is on. A public Goldman book scored about 5.7 raw. Raw 5.7 plus 2.3 is 8. That is why prompt tweaks and the offset can manufacture a pass.

Rules:

1. Freeze the reviewer prompt in `testkit/md_gate/prompt.txt` during WP-A3. Store its sha256 in `testkit/md_gate/prompt.sha256`. A test fails if `personas.py` rubric text and this file diverge. Changing the prompt is a separate package that re-runs the reference set and throws away candidate scores from before the change.
2. Score every candidate twice in the JSON: raw (`MH_REVIEW_CALIBRATION=0`) and anchored. Anchored means: shift by the offset that puts the reference set's median at 8, computed on the reference set only, before the candidate is scored. Do not fit the offset on the candidate.
3. Reference set, fixed: the Goldman board book already used in `docs/stack/reviewer-calibration.md`, plus one published consulting deck Hamza names, plus one published working model Hamza names. If he has not named them, use only the Goldman book and write `anchors: 1` in the JSON. Do not invent a second anchor. With one anchor, milestone 3 cannot claim 10. It can claim 9.
4. Reviewer noise: three calls, temperature 0 if the provider allows it, else the provider minimum. Record stdev per dimension. If stdev is above 0.5, the case is noise, not a fail of the deck, and it does not count as a pass either. Fix the reviewer setup or add a third model. Do not average noise into a pass.
5. Two models at 9, three at 10. The product default is one. Hamza names the second and the third. Agents do not pick a hidden model to shop for a higher score.
6. Hamza marks each case send, revise, or reject, on the six dimensions, before he sees the model scores (blind). The harness passes only if every case he rejects is also a harness fail, and every case the harness passes is one he marked send. Do this on two decks and two DCFs first. If they disagree, the harness is wrong. Stop. Do not change the deck to fit a wrong harness, and do not change the harness to fit one deck.
7. Case ids are frozen. Deck: `board_update`, `market_sizing`, `memo_from_dcf`, `pitch`, `edit_slide_3`, `xlsx_to_deck`. DCF: `msft`, `us_industrial`, `gulf_or_eg`, `edita`, `private_asks`, `three_statement_dcf`. Inputs live in `testkit/md_gate/cases/<id>/` and include the user words and any fixture filing. A new case is an added id, never a silent edit of an old one.
8. The builder may see the rubric checklist. It already does (`rubric_text`). It may not see the reference scores, the offset, or Hamza's marks.
9. `dcf_md.grade` stays the deterministic gate beside the model. A model score of 9 with `passed: false` from `dcf_md` is a fail. A model score of 5 with `passed: true` is a fail of the rubric, and the case is not sent.
10. Product sign-off behavior stays as it is until Hamza says to switch it to this harness. Milestone 1 does not turn calibration off in the app. The harness forces raw reporting for the gate regardless.

---

## 7. Steering rules

1. One work package per branch and pull request. Branch from the integration branch named in the kickoff.
2. Run the regression gate before you edit and after you edit. Put both summaries in the PR.
3. Never delete a test, skip a test, or loosen an assertion to get green. A wrong expected number may be updated only when you show the new measured value and the old one.
4. Never mark done without the artifact: a pytest line, a JSON file, or a checklist with a date. "Looks good" is not done.
5. Report baseline and after. For a score, both numbers and the prompt hash.
6. Stop when section 8 owns the decision. Write the question. Do not pick the other option in code.
7. Do not touch `app/engines/forge/data/slide-library/`.
8. Do not add Firecrawl, SearXNG, or PyMuPDF to shipped requirements. PyMuPDF may stay test-only, as CI already installs it that way.
9. Do not add a search key field to onboarding. Do not add Docker or a local search server.
10. Do not edit the frozen reviewer prompt inside a deck or DCF quality package.
11. Do not claim a Mac result from Chromium, or a real stream from `mock_llm_long.py`.
12. Do not bump `__version__` outside WP-C3.
13. Write meshpool in lowercase. No em dashes in user-facing strings.
14. If the full suite was not run, say so. pr-fast is not the full suite.
15. Leave Egypt and Gulf scanned filings working when you change the US path.
16. If `ci_skips.py` would fail, fix the install or the skip. Do not add the skip reason to an allow list.
17. Do not add code signing or notarization. Do not cite an unsigned build as a reason the Install rating is short of its floor.

---

## 8. Owner decisions

Recommended defaults are what agents should assume if Hamza does not answer, except where the row says stop.

| ID | Decision | Recommended default | Stop? |
|---|---|---|---|
| D1 | Default cap stays $5 per task. Explicit 0 means unlimited. | Keep $5. Already the code. | No, unless he wants a daily cap. A daily cap is a new package. |
| D2 | DeepSeek V4.1 Flash on the gateway versus the published off-peak list. | Do not change the card in this repo. Keep showing a loss when the card is above the list. | Yes, before any pricing-copy change. |
| D3 | Peak hours: show off-peak and say peak is about double, or store the doubled price. | Keep the current code: stored cost is off-peak, the line says peak is about double. Tests inject the timestamp. | Yes, before changing `usage.py` peak math. |
| D4 | Scrub. Code hides email and phone by default. OWNER_ACTIONS says they stay readable. | Keep the code. Update OWNER_ACTIONS to match, and point at mode 2 when a task must see an address. | Yes, before changing `wire.py` or `redact.py` defaults. |
| D5 | Parallel and Exa for client volume. | Off by default (`MH_PARALLEL_EXA=0`) until a license exists. No user key. | Yes, before turning the flag on in a release. |
| D6 | Gateway search server and which upstream it uses. | Ship the client dark. Do not build the server in this repo. He picks the upstream after reading cache and display terms. | Yes, for the server. The client package may land dark. |
| D7 | Jina Reader as a last-resort fetch. The gateway spec rejected third-party fetch proxies. | Do not add it. | Yes. |
| D8 | Wikipedia as a default source. Code leaves it off on purpose. | Leave `MH_WIKIPEDIA` default 0. Do not use it to pad the truth bench. | Yes, before changing the default. |
| D9 | Mojeek HTML in the default tier. | Off (`MH_MOJEEK=0`) after a fresh check. Keep the function. | No, if the flag default is off and tests pass. |
| D10 | Reviewer calibration in the product. | Leave the product offset as it is. The new harness is the release gate. Switch the product only after he trusts the harness. | Yes, before changing `passes()`. |
| D11 | Second and third reviewer models, and the second reference deck and workbook. | He names them. Until then the harness records `anchors: 1` and cannot be a 10. | Yes. |
| D12 | Gateway retention, zero data retention, EU region, PII masking per key. | Leave "(to be confirmed)" until he writes the sentence. Do not claim masking. | Yes. |
| D13 | think-cell library. | Already decided: keep it bundled. Do not move it. | Yes, before any deletion. |
| D14 | Download file names `Meshpool.dmg` and `Meshpool-Setup.exe`. | Already decided: keep them. Prose stays lowercase. | Yes. |
| D15 | Windows on ARM. | Do not offer it until a build exists. x86_64 only is honest. | No. |
| D16 | Real Mac soak, WK checklist, file-save permission, installer acceptance, `install.ps1` on Windows. | He runs the scripts the agents add. Agents do not mark these passed. | Yes. |
| D17 | Truth-set `verified` ticks. | A person who opened the filing sets the field. | Yes. |

Out of scope for this plan: code signing and notarization on Apple and on Windows. Do not add them to a work package, a milestone, or an owner decision, and do not lower Install and first run because a build is unsigned. Also out of scope, already tracked in `OWNER_ACTIONS.md`: security mailbox, private vulnerability reporting, Arabic native review, meshpool sign-in endpoints, ACP checks inside Zed and JetBrains. Do not fold them into a deck package. Sign-in stays off, so the first live model use still needs a key, and `meshpool shadow --sample` stays the keyless first result. Say that on the first screen. It is already the README.

---

## 9. How an agent reports a package

Use this shape in the pull request:

- Package id (WP-A2, and so on).
- Gate before: the summary line.
- What changed: files, and the behavior in one sentence.
- Acceptance: the command and the result, or the artifact path.
- Gate after: the summary line.
- Not done: anything in the package's acceptance you could not run, and why.
- Owner flag: none, or the D-id and the question.

A package with a blank "Not done" and a green acceptance is the only one that counts.
