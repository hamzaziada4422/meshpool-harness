# Office audit, December 2026: why one job still opens LibreOffice many times

Phase 0 of the "one LibreOffice per app session" work. This covers the audit, the measurements and the plan. No code has changed yet. Measured at commit 7ff85e56 (Dec 6, 2026) on Linux x64 with system LibreOffice 24.2.7 (`MH_SOFFICE` pointed at a logging shim). The Mac and Windows behaviour was measured on Linux with `MH_LO_RESIDENT=0`. That is the setting `lo_session.enabled()` uses on those systems: there, every conversion is a one-off `soffice --convert-to`.

## Summary

The issue is real and it is not fixed. On the Mac and Windows path, one forge deck opened LibreOffice 10 to 15 times. One sheets workbook opened it 18 to 20 times (37 `soffice.bin` processes). Two workbook jobs at once opened it 42 times (104 `soffice.bin` processes). Even on Linux, where a kept session exists, a workbook job opened it 7 times.

There are five root causes, in order of size:

1. **Every Python process gets its own LibreOffice.** `lo_session` keeps one instance per process (`_SESSIONS`, lo_session.py:314), and the one-off path makes its profile slots per process (`_ProfileSlots`, forge/common.py:356). The sheets engine's agent runs `python -m engines.sheets.check` in its shell after each edit, and every run is a new process. Every `make_deck` and `make_spreadsheet` over MCP is a new `meshpool_harness run` subprocess (office_jobs.py:146). The office MCP server and the app are separate processes too. Nothing lets one process find an instance another one started.
2. **The content cache misses on unchanged content.** Every deck render writes a fresh created and modified time into `docProps/core.xml` (docmeta.py:43). The cache key is the SHA-256 of the whole file plus its name (forge/common.py:298), so redrawing the same slides counts as a new file. Forge validates with a render after every `draw()` (build.py:3382, called from :3529, :3538, :3591, :3864, :3878, relayout.py:95 and trace.py:1127): 9 to 15 renders of `deck.pptx` per job.
3. **The same workbook is recalculated twice in one check.** `engines.sheets.check` runs `sheets/qa.recalc` (cache kind `"calc"`) and then `validate_xlsx.recalc`, which goes through `soffice_convert` (cache kind `"forge-fonts"`). They are the same bytes and the same filter, but the keys differ, so every check makes 2 launches.
4. **A new profile on every launch makes LibreOffice start twice.** On a fresh profile LibreOffice restarts itself after first-start initialisation, so each one-off launch with a new profile gives 2 `soffice.bin` processes. Only forge's in-process slots reuse a profile, and only within one process.
5. **Nine call sites build their own LibreOffice command line**, each with its own profile handling. Four of them recalculate without the recalculate-on-load setting, so **on Mac and Windows the sheets engine, `xl_values` and the agent's formula check read stale cached values.** This was verified: A2 = 20 where 30 is right.

One design constraint changes the plan. On LibreOffice 24.2, a second `soffice --convert-to` aimed at a running headless instance (same profile) is forwarded to it, but the running instance then quits after that one conversion, even with an `--accept` listener. Two one-offs at once on a shared profile fail (rc=1). So "one LibreOffice per app session" cannot be built from plain CLI calls. It needs a driver inside the running instance: LibreOffice's own Python over UNO (what `lo_worker.py` does), or a Basic macro. See decision D1.

## 1. The three modules

| Module | What it does | Called by |
|---|---|---|
| `office_runtime.py` (136 lines) | Which LibreOffice: `MH_SOFFICE`, then the bundled copy in `<app>/vendor/libreoffice`. A system copy is used only outside the packaged app, and only with `MH_ALLOW_SYSTEM_SOFFICE=1`. Also the plain-language "not available" reasons and the `Unavailable` error. | Every finder: `config.find_soffice`, `forge/common.find_soffice`, `office_mcp_server._soffice`, `goal._soffice`, `office_guard._soffice`, `soffice_cli`, `sheets/qa`, `xl_values`, `core.py` |
| `lo_run.py` (224 lines) | How a LibreOffice process runs: a clean environment (`soffice_env`, which drops `PYTHONHOME`, `PYTHONPATH`, `DYLD_*` and `LD_PRELOAD`), clearing the macOS quarantine flag, one-off runs in their own process group (`run_soffice`, `kill_tree`, `kill_live`), one retry on a cold start, and failure text. | All 9 one-off call sites below, `lo_session`, `soffice_cli` |
| `lo_session.py` (379 lines) + `lo_worker.py` | A kept LibreOffice with `--accept`, driven over UNO by `lo_worker.py` running in LibreOffice's own Python. One per **process**, one job at a time (a lock with a 30 s busy wait), closed after 120 s idle, restarted on a broken link. **On by default on Linux only**: it was switched off on Mac and Windows on Dec 1 (f94eeab5) after LibreOfficePython crashed 15 times in 10 minutes on the owner's Mac. | Every converter tries `lo_session.convert` first, then falls back to its own one-off run |

**How they relate.** They are layers, not competing approaches: which binary (`office_runtime`), how to run a process (`lo_run`), a kept instance (`lo_session`). The overlap is **above** them. There is no single "convert this file" function, so every caller reimplements "try the session, then a one-off with my own profile":

| Call site | Profile | Fonts and recalc on load | Cache | Flags |
|---|---|---|---|---|
| `forge/common.soffice_convert` (:411) | per-process slots (up to 3) | yes (`_profile_fonts`) | yes, 600 s, keyed by name and bytes | `--headless --norestore --nologo --nodefault` |
| `sheets/qa.recalc` (:48) | new temp profile per call | **no** | yes, kind `"calc"` | `--headless --calc --norestore` |
| `office_mcp_server.convert_document` (:1589) | new temp profile per call | **no** | no | `--headless` only |
| `xl_values._recalculated` (:134) | new per call | **no** | no | `--headless --calc --norestore` |
| `agent/core._recalc_formulas` (:3052) | new per call | **no** | no | `--headless --calc` (no `--norestore`) |
| `agent/goal._renders` (:616) | new per call | no | no | `--headless --norestore` |
| `office_guard.convert` (:96) | new per call | no | no | `--headless --norestore` |
| `forge/kb_ingest.thumbnails` (:387) | one per batch | yes | no | `--headless --norestore` |
| `soffice_cli` (agents' shells) | new per command | yes | no | adds `--norestore`, plus `--headless` when converting |

Other duplicates: `_kill_tree` in forge/common.py:223 duplicates `lo_run.kill_tree`, and `_group_kw` exists in both `lo_run` and `lo_session`. `_profile_fonts`, the only profile builder, lives in `engines/forge/common.py`, so `meshpool_harness` imports it from an engine.

## 2. Launch counts

The shim logs every launch (time, PID, parent, arguments). A Python hook logs the caller's stack and the content hash of each input. A process monitor records every `soffice.bin` with its ancestry. "LO busy" is the time any `soffice.bin` was alive. Wall time is dominated by model calls, so it says little about LibreOffice on this fast machine (0.5 to 0.8 s per launch here, several seconds on a laptop).

| Scenario | Mode | Launches | `soffice.bin` processes | Peak at once | LO busy | Wall |
|---|---|---:|---:|---:|---:|---:|
| Forge deck (DCF brief, no input file) | Mac/Win | 15 | 16 | 1 | 7.9 s | 143 s |
| Forge deck on a supplied finance model | Mac/Win | 10 (9 renders of `deck.pptx` + 1 recalc of the model) | 12 | 1 | 7.3 s | 108 s |
| Forge deck on a supplied finance model | Linux default | 1 (kept session) | 2 | 1 | – | 45 s |
| Sheets workbook (3-statement SaaS) | Mac/Win | 18 shim + 2 in-process gate = 20 | 37 | 2 | 13.0 s | 513 s |
| Sheets workbook (same brief) | Linux default | 7: 6 kept sessions (one per `sheets.check` process) + 1 for the in-process finish gate | 13 | 2 | – | 589 s |
| `make_deck` over the office MCP server (stdio client, as Hermes does) | Mac/Win | 12 | 15 | 2 | 6.2 s | 117 s |
| `convert_document`, one call | Mac/Win | 1 | 2 | 1 | 0.7 s | 1.4 s |
| `convert_document`, one call | Linux default | 1 kept session + its Python worker | 2 | 1 | – | 0.9 s |
| Two workbook jobs at once | Mac/Win | 42 | 104 | 2 | 32.9 s | 142 s |

Notes:

- Hermes is not installed in this container. The MCP row drives `meshpool_harness.agent.office_mcp_server` over stdio with a small client (`initialize`, then `tools/call make_deck`), which is the same protocol path Hermes uses.
- `make_deck` over MCP routes to the `slides` engine in a job subprocess, so its count is the forge pattern plus the server process.
- An earlier workbook run (147 s, 4 shim lines but 17 `soffice.bin`) ran before the ancestry monitor existed, and its numbers do not reconcile. The rerun above has shim and monitor in agreement and replaces it.
- Every one-off launch on a new profile shows as 2 `soffice.bin` (the first-start restart). Two zombie `soffice.bin` processes from my own spike inflated the Linux default rows by 2, and they are subtracted above.

## 3. Cause of every extra launch

| Launches beyond the first | Cause | Where |
|---|---|---|
| Forge: 9 to 14 extra renders of `deck.pptx` | `validate(render=True)` after every `draw()`, including the redraw after an undo that puts back slides already rendered. Each redraw restamps `docProps/core.xml`, so the bytes change and the cache misses. | build.py:3382; docmeta.py:43; key at forge/common.py:298 |
| Forge: renders whose bytes really changed | Real new versions (repair rounds). These stay, at one render per distinct version. | build.py:3528 loop |
| Sheets: 2 launches per `engines.sheets.check` call | qa.recalc and validate_xlsx.recalc recalculate the same bytes under different cache kinds | sheets/qa.py:39, validate_xlsx.py:273 |
| Sheets: a fresh LibreOffice per check | Every check is a new Python process started by the engine's agent from bash, so it gets a new profile and a new instance (and on Linux a new kept session with its own UNO worker) | the engine's own shell calls, `lo_session._SESSIONS` per process |
| Every one-off: a second `soffice.bin` | A new profile triggers LibreOffice's first-start restart | `tempfile.TemporaryDirectory()` profiles at every site in section 1 |
| MCP and job path: a new instance per job | `OJ.start` runs `python -m meshpool_harness run ...` per job, so the job, the MCP server and the app each have their own | office_jobs.py:146, :443 |
| Linux: possible restart mid-job | The kept session closes after 120 s idle (`MH_LO_IDLE_S`), and model calls in a deck build often take longer than that | lo_session.py `idle_s()` |
| Two jobs: no limit across processes | Each process limits itself (3 slots or 1 session), and nothing coordinates processes | – |

Checked and **not** a cause:

- Starting LibreOffice through the `.app` or `open`: `office_runtime` runs `LibreOffice.app/Contents/MacOS/soffice` directly.
- The user's own profile: every app path passes `-env:UserInstallation`.
- The finder ignoring `MH_SOFFICE`: all app code honours it. `SOFFICE` is honoured nowhere.

Several one-off paths lack `--invisible`, `--nolockcheck`, `--nologo` and `--nodefault` (section 1 table), which matters for a Mac user.

## 4. The old hypotheses (from 8d42a8a), checked

| Hypothesis | Status today | Evidence |
|---|---|---|
| Several separate launchers | **Still present, changed form.** All use one finder and `lo_run.run_soffice`, but 9 sites build their own command and profile. Testkit runs bare `soffice` with no profile. | Section 1 table; testkit/practical/practical.py:115, :245; tests/test_edit_office.py:73 |
| docread tells the agent to run `soffice` in bash | **Still present** | docread.py:157 |
| Finders disagree (`SOFFICE`, macOS path) | **Fixed in app code**: all delegate to `office_runtime.resolve()`. `SOFFICE` is not read anywhere (`MH_SOFFICE` is). **Tests still disagree**: 20 test files detect LibreOffice with `shutil.which` only, so they skip on a Mac (`/Applications`) and on the Windows CI job. | test_brand, test_rr_b1_xl_values_cells, test_visual_qa, test_forge_data_pages, test_p3_battery, test_sheets_turn_cap, test_look_review, test_finance_pages, test_credit_engine, test_sheets_finance, test_previews, test_sheets_honest_checks, test_ui_deck_viewer, test_sheets_review, test_sr_sandbox_office, test_rescore3_behaviour, test_ledger017_engines, test_sheets_statements, test_workbook_truth, test_rr_xlsx_values |
| Sheets recalc without recalc on load (stale values) | **Still present on Mac and Windows** (one-off path). Correct on Linux only because the kept session calls `calculateAll()`. The same bug is in `xl_values` and `core._recalc_formulas`. | Reproduced: a workbook whose input was edited with the cache kept gives A2 = 20 (stale) from `sheets/qa.recalc` and `xl_values._recalculated` with `MH_LO_RESIDENT=0`, and 30 from forge's `soffice_convert` |
| `convert_document` uses the user's real profile | **Fixed**: it uses its own temp profile (office_mcp_server.py:1589). The testkit and one test still use the default profile. | as above |
| The same deck rendered again and again | **Still present.** The chart-label fix now renders only for bubble charts with labels (render.py:5330). Review reuses a cached PDF only when the bytes match. The 9 to 15 renders per job come from validation after each draw plus the timestamp cache miss. `review.render_pngs` still gets no `pdf_path`. | Section 3 |
| Timeouts kill only the launcher | **Fixed in app code**: `lo_run.run_soffice` uses a process group or `taskkill /T`, and `lo_session` kills the tree. (My spike showed the external `timeout` command leaves `soffice.bin` running, which is what the old code did.) | lo_run.py:121–147 |
| No limit on conversions at once | **Still present across processes** (see section 3). In one process the one-off path allows 3 at once (profile slots). | – |

## 5. Decisions needed before phase 1

**D1. How the single instance is driven on Mac and Windows.** This decides whether "one LibreOffice per app session" is reachable there.

| Option | One instance per session? | Risk |
|---|---|---|
| A. LibreOffice's own Python over UNO (today's `lo_worker`, or unoserver) on every platform | Yes | The exact thing removed on Dec 1 after the crash dialogs. Started once per app session instead of once per process it would crash far less often, but every crash still shows macOS's dialog. |
| B. A Basic macro that runs inside the one `soffice.bin` and serves a spool folder (no Python, no UNO client) | Yes | Unproven. My spike could not run here because Ubuntu's system LibreOffice ships without the Basic runtime. Needs a test on the bundled LibreOffice on a real Mac and Windows. |
| C. A single broker that runs serialized one-off conversions on one warm, versioned profile | No: one short-lived `soffice.bin` per distinct conversion, never two at once | Low. With the cache fixes this is about 3 to 6 launches per deck instead of 10 to 15. |

Recommendation: build the broker, queue, cache, profile and counters now. They are platform-independent and remove most launches on every platform. The driver plugs in behind them: UNO on Linux (proven), C on Mac and Windows until B is spiked on real hardware. Then switch to B if it holds. I cannot run the Mac or Windows spike from this container.

**D2. Finder order.** You asked for `SOFFICE`, then PATH, then the macOS app, then Program Files. The repo's policy (office_runtime.py docstring, enforced by tests) is that the packaged app uses only the LibreOffice it ships, never the one the user installed: fonts, version and the pruned build are tested together. Proposal: honour `SOFFICE` as an alias of `MH_SOFFICE`, then the bundled copy, then PATH, `/Applications` and Program Files, but the system copies only outside the packaged app (as today, without needing `MH_ALLOW_SYSTEM_SOFFICE`). Tests use the same finder.

**D3. Where the broker lives.** It is a small `python -m meshpool_harness.office_runtime serve` process. The first caller starts it detached, it owns LibreOffice and the queue, and it exits after idle and when the app quits. Every process connects to it: the app, the CLI, the MCP server, job subprocesses, `sheets.check`, and the agents' `soffice`. The alternative is a thread in whichever process came first, but the instance would then die when a CLI job or MCP server exits. Transport: 127.0.0.1 with a random port and a token in a 0600 file under the app data folder, plus a lock file. AF_UNIX is not dependable on Windows.

## 6. Plan

**Owner.** `office_runtime.py` becomes the one module that starts LibreOffice. It is already the finder everyone imports and is named for the job. It absorbs `lo_run` (process control, environment, quarantine, failure text), `lo_session` (the instance and driver logic), forge/common's cache, profile slots, `_profile_fonts` and `_kill_tree`, and the 9 converter bodies. `lo_worker.py` stays as a separate file because it runs inside LibreOffice's Python and cannot import meshpool. `lo_run.py` and `lo_session.py` are deleted. Their names stay importable for one release only if a test still needs them.

**Phase 1 (me alone), each step committed with tests:**

1. One finder (D2), with `SOFFICE` honoured. Tests use `office_runtime.find_soffice()` through one shared pytest marker, which fixes the 20 PATH-only files.
2. One profile in `<app data>/office/profile-v<N>`, built once (fonts, Segoe UI to Selawik, OOXML and ODF recalc always, no first-start wizard, no recovery, and the first-start restart done at build time). Rebuilt only when `PROFILE_VERSION` changes.
3. The broker (D3): lock file, stale lock and stale instance cleanup at startup, one bounded queue, a per-job timeout, kill the whole tree and restart once, then retry once, cleanup on exit and on SIGTERM and SIGINT. The driver per D1.
4. Cache: the key is the SHA-256 of the content with `docProps/core.xml` excluded for OOXML, plus the target filter and the profile version. No filename, no `kind`. Single-flight per key, so concurrent identical requests wait for one conversion. LRU bounded by size.
5. API: `available()`, `status()`, `convert(src, to, out_dir)`, `render_pdf(pptx)`, `render_pngs(pptx, pages, width)`, `recalc(xlsx)`. Errors say "not installed", "timed out" or "could not convert" plainly. The client is transparent: in-process callers and subprocesses use the same calls.
6. Counters per job id (`MH_OFFICE_JOB`, inherited by child processes): launches, conversions, cache hits, queue wait and convert time. Written into `qa.json` under `office`.
7. Guard test: fails if `soffice`, `libreoffice` or `--convert-to` appears in a subprocess call outside `office_runtime.py`, `lo_worker.py` and `packaging/` (the packaging build and prune tools run the binary on purpose). `soffice_cli.py` becomes a thin client.
8. The contract and the ground rules go into a new root `AGENTS.md` (with `CLAUDE.md` pointing to it), so subagents inherit them.

**Phase 2 (parallel worktrees, built against phase 1 without changing it):**

- **A, forge:** move every forge caller to the API. Validate once per distinct deck version (the cache does this, plus no restamping of core.xml when nothing changed). Pass the validated PDF into `review_deck` and `layout_review`. `kb_ingest` and `refbar` go to the API too.
- **B, sheets and credit:** `sheets/qa.recalc`, `validate_xlsx.recalc`, `finance_pages`, `xl_values`, `core._recalc_formulas` and the credit workbook tests move to the API. Add a stale-value test for each path (like test_recalc_fresh.py, under `MH_LO_RESIDENT=0` and `=1`). Fix the temp folders listed below.
- **C, harness:** `convert_document`, `goal._renders` and `office_guard.convert` move to the API. docread.py:157 points to `convert_document`. Add the finish gate in code: at turn end, every .pptx, .xlsx and .docx written or changed in the turn, in the outputs folder or the work folder, is checked with `check_deck`, `check_workbook` or `check_document`. Failures go back as fix instructions for up to 2 rounds. Anything that still fails is recorded in the answer and in `qa.json`. It runs in the shared turn loop, so the built-in agents, Hermes, Pi and the ACP harnesses all get it (today there is only a prompt line at core.py:498 and a model grader in `core.py`). `make_deck` and `make_spreadsheet` become the default route in the instructions, the skills and the MCP descriptions. Edit helpers on the office MCP server and in a skill, built on forge code: `fit_text` (measured metrics, sizing.py and typescale.py), `place_on_grid` (layouts), `add_chart` and `add_table` (native, render.py), `write_cells` (the sheets builder's input, formula and link colours and formats), `recalc_and_read`.
- **D, bug hunt** outside office code: the low-risk items in section 7.

**Phase 3 (me alone):** merge, run the full suite and the practical testkit, rerun every row of section 2 with the same shim, and run the proof matrix: 3 deck briefs and 3 workbook briefs through forge directly, `make_deck` over MCP (Hermes if it installs here, otherwise the stdio client), a general agent writing the file, and an edit of a supplied file. Then the before and after table.

**Targets.** One `soffice.bin` for the whole session on Linux, and on Mac and Windows once D1-B is proven. Until then, never more than one at a time and one launch per distinct file version. Zero stale recalcs. Each distinct file version converted at most once per job, shown in `qa.json`.

## 7. Bug hunt: the same four patterns elsewhere

Reported by a separate read-only pass. The items marked "checked" I confirmed in the code myself; the others are to be confirmed when fixed. "Low" means the fix is local and testable, and these go to agent D. "Medium" items wait for your approval with the fix written.

**Copied helpers that drifted**

| Finding | Risk | Fix |
|---|---|---|
| pypdfium2 (not thread-safe) has two unrelated locks (pdfpages.py:163, ui/previews.py:51) and about 14 callers with no lock (ocr.py:261, docfigures.py:232, view.py:58, look.py:986, office_guard.py:114, forge/review.py:128, kb_ingest.py:408, refbar.py:278, master_check.py:464, render_qa.py:126, validate_pptx.py:232 and :527, whitespace.py). The forge run printed many `pypdfium2 ... AssertionError` finalizer errors. | medium | one shared lock and one `render_pdf_pages()` helper |
| About 10 `_kill_tree` copies. core/tools.py:689 returns early when the shell has exited, so its process group survives (checked). acp.py:146 kills psutil children only. core/mutate.py:207 kills no tree on Windows. | medium (tools.py), low (others) | one helper that always kills the group |
| bash: core.py:1347, extras.py:317 and hrouter/packs.py:532 use `which("bash")` instead of `config.find_bash` (can hit WSL bash on Windows) | low | `C.find_bash()` |
| node and npx: core/tools.py:1681, packs.py:520 and onboard.py:319 ignore `MH_NODE` and the bundled node | low | `bundled.node_exe()` |
| git: about 9 sites use bare `git`, which on a Mac without the Xcode tools can show the install dialog. gates.py has no timeout. | low–medium | one `git_exe()`, plus timeouts |
| PDF fonts: office_mcp_server.py:355 `_pdf_font` has its own path list, ignores the bundled Noto Arabic, and is not cached | low | reuse `font_file`, add `lru_cache` |
| Front matter: extras.py:144 parses without `clean()`, so a BOM makes a path-scoped rule load everywhere | low | `SK._front_list` |
| Slide count: core.py:2653 counts `slideN.xml` parts, orphans included (checked) | low | count `sldId` |

**Expensive work repeated on unchanged input**

| Finding | Risk | Fix |
|---|---|---|
| Deck renders (section 3) | – | phase 1 cache and phase 2 A |
| build.py:3906 `layout_review` renders again what `review_deck` just rendered (checked) | low | pass the PNGs or PDF through |
| grader.py:257 starts a Playwright browser per page on every grade | low | one browser per grade |
| office_mcp_server.py:376 parses a large CJK or Arabic TTF on every non-Latin PDF | low | memoize |
| review.py:285 and grader.py:270: a timed-out model call keeps running in an abandoned thread while the next model is tried, so it is paid twice | medium | pass the timeout to the client |
| pdfpages.py:171 reopens the PDF per page; view.py re-rasterizes on every call | low | one open document; mtime cache |

**Subprocesses that can outlive their caller**

| Finding | Risk | Fix |
|---|---|---|
| code/gates.py:53, code/testcmd.py:15: killing `docker exec` on a timeout leaves the command running in the container | medium | the pidfile and `docker exec kill` pattern from core/tools.py:2166 |
| cicd.py:253: `npx open-code-review` with no group and no atexit | medium | new session and tree kill |
| goal.py:543 (gate commands), tui.py:1665 and :962, tools_store.py:283, browser_mcp_server.py:217, desktop.py:181, mcp.py:378, workbench.py:808 and :1541: `subprocess.run(timeout=)` without a group | low | a Popen and killpg helper |
| awake.py:49: `systemd-inhibit ... sleep infinity` without atexit, so sleep stays blocked if meshpool dies (checked) | low | atexit, or tie it to the parent PID |
| grader.py:262: an abandoned Playwright thread on timeout | low | `review_interact.Worker` |
| testkit: about 12 harness runs with `timeout=` and no tree kill | low | `testkit.run_tree()` |

**Unbounded parallelism and temp folders**

| Finding | Risk | Fix |
|---|---|---|
| LibreOffice across processes (section 3) | – | phase 1 broker |
| scanread.py:1236: 6 OCR threads inside `docread._SLOTS` (cpu/2), each with ONNX threads | low | 4 with vision, 1 without |
| critics.py:300 × :124: nested pools, 8 or more vision calls at once | low | a global model semaphore |
| Temp folders never removed: forge/review.py:125, ui/deckbar_api.py:102, forge/engine.py:104, assistant.py:1192, view.py:123, ooxml_check.py:70, icons/__init__.py:81, workbench.py:1541 (a half clone reused after a timeout) and the testkit | low | `TemporaryDirectory`, or rmtree in `finally` |
| The forge profile-slot root and `lo_session` profiles are new per process and per start | – | phase 1 versioned profile |

Every item above gets a final status (fixed, left for approval, or not a bug) in this file at the end of phase 3.

### Status at the end of phase 3

| Finding | Status | Where |
|---|---|---|
| pypdfium2 without one lock | fixed: one app-wide lock (`pdfium_lock`) for every call, and pages, text pages and bitmaps closed before their document. The `render_qa` finalizer errors are gone. | 7b3a8dc0 |
| `_kill_tree` copies | fixed: one helper (`proctree.kill_tree`) that always kills the group, even after its leader exited. tools.py, acp.py, harnesses, claude_signin and mutate use it. | 649092e4 |
| bash, node and npx, git finders | fixed: `config.find_bash`, `bundled.node_exe`, `bundled.git_exe`; gates' host git calls have a 60 s limit | 693e7ef5 |
| PDF fonts | fixed: each script's font read and registered once per run, with the bundled fonts first | 6a333349 |
| Front matter with a BOM | fixed: `skills.clean` and `_front_list` | 24be888e |
| Slide count | fixed: counts `sldId` | 24be888e |
| Deck renders | fixed: the content cache ignores `core.xml`, including inside embedded workbooks, and forge makes one render per deck version per job (`deck_pdf`) | phase 1, be4c56d2, phase 2 A |
| `layout_review` renders again | fixed: the review takes the job's PDF of that deck version | phase 2 A |
| A grader browser per page | fixed: one Chromium per grade, in its own process | 6a333349 |
| CJK and Arabic TTF parsed per PDF | fixed with the PDF fonts item | 6a333349 |
| A timed-out model call keeps running (review.py, grader.py) | **left for approval.** The reviewer calls now share one bound (`MH_REVIEW_CONCURRENCY`, default 4), and a slot is freed only when the call really ends, so abandoned calls cannot pile up. Fully ending one needs a wall-clock deadline in `core/wire.send` that closes the socket. The client takes no timeout today, and the socket timeout bounds each read, not the call. That changes the shared model client, so it waits for your go-ahead. | 6a333349 |
| pdfpages reopens the PDF per page | fixed: one open document per call | 6a333349 |
| view.py re-rasterizes on every call | not changed: the costly step, the LibreOffice conversion, now hits the content cache. Drawing a few pages is about 0.1 s each. | – |
| docker exec left running in the container | fixed: the code engine's gates and test discovery write the command's pid in the container and kill its group there on a timeout, as the agent's own docker commands already did (shared `proctree.docker_exec`) | f94d0870, 47d27c2f |
| cicd `npx open-code-review` | fixed: own group, output to files (a full pipe no longer stalls it), tree kill on a timeout or stop, temp folder removed | f94d0870 |
| `subprocess.run(timeout=)` without a group (goal gates, TUI, tools store, Chromium download, macOS PATH read, MCP login env, GitHub clone) | fixed: `proctree.run`. A timed-out clone removes its half copy. | 2034197f |
| awake.py `systemd-inhibit` | fixed: own group, ended at exit with its `sleep` | 6a7df8a9 |
| grader's abandoned Playwright thread | fixed with the grader browser item | 6a333349 |
| testkit harness runs | fixed: `gradekit.run` ends the whole group on a timeout | b42db62a |
| LibreOffice across processes | fixed: the phase 1 broker | phase 1 |
| scanread OCR threads | fixed: 4 workers with a vision model, 1 with the local reader | 6a333349 |
| critics' nested pools | fixed: one shared bound on reviewer calls | 6a333349 |
| Temp folders never removed | fixed: `tempdirs` (per-job folders removed at exit and aged out in a running app; per-process folders removed at exit) | a89147ec |
| Profile-slot root and `lo_session` profiles new per process | fixed: the phase 1 versioned profile | phase 1 |

## Reproducing the measurements

The shim, the Python hook, the process monitor and the scenario scripts are small shell and Python files. They will be committed under `testkit/office_launches/` in phase 1, so phase 3 reruns the same thing. The shim sits beside a `soffice.bin` symlink so `lo_session.real_office()` still accepts it.
