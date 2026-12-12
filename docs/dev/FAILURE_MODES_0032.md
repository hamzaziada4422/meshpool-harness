# Engine failure modes for 0.0.32

This lists every way the four engines (slides, sheets/DCF, documents, data) and the job runner they share were found to fail. The sources are the Mac logs from Dec 8 to 10, the reaper repro, the chaos and load runs, and four code audits. Each entry gives the cause, its status and the fix.

Status values:
- **0.0.31**: shipped in 0.0.31.
- **branch**: fixed on `claude/pensive-tesla-ba6o6n`, with the commit.
- **open**: not fixed yet; the proposed fix is given.

## Root cause of "the engine stops on its own"

Commit 0afb4723 (0.0.30) made office calls answer after about 30 s while the build runs on in the background. The MCP idle reaper (`mcp._reap_loop`, 60 s idle) then saw a server with no open call and stopped it mid-build, and the build was lost.

On Dec 10 (0.0.30), 32 of 33 builds were not delivered. The logs show 32 server_exit incidents and 31 job_lost incidents ("job table no longer holds the job").

The fix is the busy marker in `agent/busy.py` (5e26ce57, 0.0.31): the reaper leaves alone a server that still has a build running.

`testkit/reaper_repro.py` reproduces it under the weak-laptop cgroup (2 cores, 3 GB):
- On 0.0.30, the deck was lost at 55–58 s in both runs.
- On the branch, the deck was delivered in both runs, and the server was stopped only after delivery.

## Shared job runner (affects slides, sheets and data background builds)

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| R1 | Build lost about 60 s after its call answered | Idle reaper stopped the server mid-build | 0.0.31 (busy.py) |
| R2 | Build lost when the app updates itself | `quiesce()` saw no live chat working and let the update restart the app while a background build ran | branch 31c989ce: the update waits while any build runs |
| R3 | Long build (over 2 h with sleep) dropped by the reaper | busy marker expired after 2 h | branch 08c245a6: MAX_S 24 h |
| R4 | Build deadline used up while waiting for a slot | MH_JOB_DEADLINE was set before the memory slot wait | branch 08c245a6: set just before the engine starts |
| R5 | Engine killed as an orphan | Guard compared against the server pid, not the app pid | branch 08c245a6: `note_parent()` records the app pid |
| R6 | Adopted build (after a server restart) dropped by the reaper | Adopted wait did not hold busy or keep-awake | branch 08c245a6 |
| R7 | DCF restarted by its own writes | `_slow` stamped a folder's mtime, which changes as the build writes | branch be4bf866 |
| R8 | Engine built with the wrong model | CLI `run` did not pass the chat's model to MH_MODEL | branch 9866e0ce |
| R9 | Engine hangs or crashes opening a chart window on a headless run | matplotlib default backend | branch 9866e0ce: MPLBACKEND=Agg |
| R10 | Engine killed after it saved its file: nothing delivered | Non-zero exit with no result JSON was treated as total failure | branch 49d64929: the saved file is delivered as a draft, with the reason |
| R11 | Server restarted after a job ended: status says "lost" | `disk_job` had no state for a done job without files | branch 39cb09c2: "ended" state with how it ended |
| R12 | Killed build rebuilt endlessly | No limit on rebuilds of the same request | 0.0.31 (96f3b619): rebuilt once, then a plain stop |
| R13 | A Stop or an engine error blocked the next build as "stopped twice" | The rebuild limit counted any job with no result | branch 31c989ce: only killed builds count |
| R14 | Progress and checks shown in the wrong chat (Costco) | `checks.current()` fell back to the global pointer of the newest run | branch 5aa7a773: a chat-bound ContextVar and MH_CHECK_CHAT; never the pointer when the chat is known |
| R15 | Model call drops (429/5xx/reset) end the build | No retry in engine model calls | 0.0.31 |
| R16 | Laptop sleep ends the build by deadline | Deadline counted sleep | 0.0.31 (AwakeClock, keep-awake while a job runs) |
| R17 | Stop does not reach a background build | Stop went only to the chat loop | 0.0.31 |
| R18 | Windows: busy and guard pid mismatch | The venv `python.exe` redirector starts a child with a different pid | branch 4902bef2: the pool gives each server a key (MH_BUSY_KEY) and folder (MH_BUSY_DIR); the marker is named by the key |
| R19 | Closing the office server ends the engines of other chats with it | `taskkill /T` (Windows) and the process-tree kill (all systems) reach every engine the server started | branch a327bb96: mitigated by resume, not prevented. An engine ended this way keeps its finished steps and the next server resumes it. Stop itself goes per chat (stop_scope), so it never reaches another chat's build |
| R20 | Dead job looks alive | pid reuse fools `_pid_alive` | branch 4902bef2: job.json keeps each process's start time; a pid with another start time is not the job |
| R21 | Two adoptions of the same job; adoption window 45 min | No adoption lock | branch 4902bef2: a claim file per job folder; an engine still running is adopted up to 6 h after it started |
| R22 | Builds oversubscribe memory when two office processes run | Slots were counted per process, not per machine | branch 4902bef2: each process publishes its running builds under `<home>/office-slots`; admission counts all live ones |
| R23 | Windows long paths and long command lines fail | MAX_PATH and the 32k command line limit | branch 4902bef2: long requests go to the engine as `--request-file`. Paths over 260 characters are still open: they need Windows long-path support turned on, or a shorter job folder, and must be tested on Windows |
| R24 | A "NOT SAVED" delivery triggers a full rebuild | Delivery failure is reported as failure | branch 4902bef2: the same request copies the kept file again instead of rebuilding |
| R25 | Other clients' timeouts count as a Stop | A cancel reading "Request timed out" was taken as Stop | branch 4902bef2: a cancel that says the client gave up waiting detaches; the build goes on |
| R26 | The busy marker silently fails | MESHPOOL_HOME differs between app and server, or the folder is not writable | branch 4902bef2: the pool names the folder (MH_BUSY_DIR); a failed write is recorded once as an incident |
| R27 | A killed engine loses all its work | No checkpoints | branch a327bb96: steps are journaled; a killed engine is resumed from its last step up to twice, also by a new server; the agent loop resumes by turn |
| R28 | A crashed, frozen or stuck engine reads "Still working, nothing failed" for up to 30 min | No heartbeat; the server's own "still building" lines counted as progress | branch f8ff3947: each job writes `.heartbeat.json` (stage, step, model calls in flight); the runner judges it in awake seconds and ends a frozen engine (120 s), a model call with no answer (15 min) or a step with no progress (15 min), then resumes it; progress lines show the engine's real stage and model wait |
| R29 | Wrong cause in the report: a guard kill or a deadline read "ran short of memory"; an error read "stopped by the computer"; log lines after a signal were dumped raw | Exit classified by return code only | branch f8ff3947: the guard writes `.engine-exit.json` (deadline, app closed); `_stop_cause` names error, signal, hang, time limit or closed app |
| R30 | A later or reworded request handed an earlier or orphaned build's file (B8) | Adopted jobs kept inputs as (path, None, None), so [] matched any request; a superset of words attached to a running build | branch f8ff3947, 1139a5fd: job.json keeps input fingerprints; adopted jobs never take reworded requests; added numbers or revision words (add, in Arabic, without...) start a new build |
| R31 | A build that ends after its turn tells no one | The chat's watcher stops with the turn | branch f8ff3947: `job_notices.py`: a desktop notification, and the agent's next turn in that chat is told what ended |
| R32 | No way to pinpoint a failure from logs | No per-job trace | branch f8ff3947: `trace.jsonl` per job (start, stages, steps, each model call with role, seconds, tokens, error; tracebacks; hangs) |

## Slides

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| S1 | `ValueError` in forge.merge on "Book (2).xlsx" | add_slides/revise_slides were given a workbook as the deck | branch 2e87f98f: refused with a pointer to make_deck with files |
| S2 | LibreOffice crash while rendering | Bundled LibreOffice ScInputHandler timer crash | 0.0.31: run once more; lock left by the dead run cleared (1c37ff97). See L1 and L7 |
| S3 | One-slide request looped through 8 decks, 16 min | Review loop had no stop | 0.0.31 |
| S4 | Gateway outage fails the storyline step | Outage not treated as transient | branch 83103b1e: the storyline call waits out an outage (10/20/40/60 s, up to 5 min) |
| S5 | A crash mid-build delivers whatever pptx is found and drops the error | Salvage path ignores the exception | branch 83103b1e: the saved deck is delivered as a draft named so, with the error as the reason |
| S6 | Render step crashes the build | Only some exception types caught | branch 83103b1e: any render or measuring error is a "not checked" note; the deck ships |
| S7 | 420 s budget used up by sleep on Windows | `time.monotonic` counts sleep there | branch 83103b1e: the budget uses an awake clock (Windows unbiased interrupt time) |
| S8 | One failed post-step skips the rest | Post-steps share one try block | branch 83103b1e: one try per finishing step |
| S9 | Deck open in PowerPoint fails after the whole build | Locked target found only at save | branch 83103b1e: a locked deck is saved beside it as "Name (2).pptx" and the reply names it |
| S10 | Two inputs with the same name: one dropped | Inputs keyed by file name | branch 83103b1e: inputs with the same name are staged under distinct names |
| S11 | Strict mode crashes on missing facts | NeedFacts not caught | branch 83103b1e: turned into the question to the user |

## Sheets and DCF

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| X1 | "no statement years" with no next step | Reader found no years | 0.0.31: guidance to read the statements and pass them |
| X2 | Same, but the reason was lost (no OCR, no vision model, no year in the headings) | The raise dropped `fin.notes` | branch 8c341605: the reader's notes are in the message |
| X3 | PDFium error passed raw | Damaged, encrypted or non-PDF file | branch da17306f, 0.0.31 (9babb5fa) |
| X4 | DCF sent back for review rounds after an engine build | Gate re-reviewed a fresh engine DCF | 0.0.31 (3192b297) |
| X5 | dcf_build_crash ("list index out of range") | Live research step | 0.0.31: recorded, rebuilt once with research off |
| X6 | Rebuild caps disagree; reset on restart | `_dcf_md_pass` and `_dcf_summary` keep separate caps in memory, keyed by company string | branch cef3179a: one cap (MH_DCF_REBUILDS, 4) for the summary and the MD review, counted in dcf_builds.json in the chat's job folder |
| X7 | Agent loops on recalc_failed | A crashing LibreOffice blocks, a missing one passes | branch cef3179a: a crash that persists after the retry is the warning "values not recalculated or checked", same as a missing LibreOffice |
| X8 | Values silently unchecked on big models | xl_values skips over 5000 formulas or 25 MB | branch cef3179a: the skip and its reason are said in the checks; the workbook is marked not checked |
| X9 | Three-statement model is a dead end for 20-F, IFRS or non-US companies | The recipe ignores attached files | branch cef3179a: attached statements (PDF, image, statements JSON) are used before the SEC; attached .xlsx is not read this way yet |
| X10 | Recipe errors hidden | Exceptions fall back silently to the agent loop | branch cef3179a: recorded as an incident and the loop's task says which recipe failed and why |
| X11 | Review round switches recipe or company | Not pinned | branch cef3179a: recipe, company and ticker pinned for the job |
| X12 | Three-statement path refetches SEC data each round | No cache on that path | branch cef3179a: SEC data and ticker list cached in the job folder and read from the chat's shared cache |
| X13 | Three-statement scaffold blocks the call | Runs synchronously inside the call | branch cef3179a: bounded wait; a later call waits on the same build instead of starting another |
| X14 | Offline retry leaks into other chats | `_SAFE_RETRY` changes `os.environ` for the whole process | branch cef3179a: per-thread switches (engines/valuation/knobs.py); os.environ is not touched |
| X15 | "Make me an X DCF and investment memorandum" runs forever and delivers nothing | A chat reply had no time or step limit; the rebuild cap was text only and "fix before you reply" kept the model rebuilding, so the memo never started; polling and calls with new arguments counted as progress | branch (this change): hard reply limit MH_TURN_MAX_S (25 min, awake time): at 80% no new builds or research and the missing part is written from what exists; at the limit tools are off and the reply names what was made and what is not, never empty. One send-back cap for all finish checks (MH_SENDBACKS, 8). The office server refuses a build past the cap with nothing new from the user, and the NOT READY reply sends the model on to the memo (sheets branch) |
| X16 | The DCF engine is not started for "a DCF and memo for X" or "an X DCF" | valuation_target wanted the company right after "DCF of/for" | branch (this change): the company is also found after the other items asked for, and before the word DCF |

## Documents (make_document, make_pdf, convert_document; run inside the office server)

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| D1 | Server stopped while converting | Same as R1 | 0.0.31 |
| D2 | LibreOffice killed while converting | Crash or memory | 0.0.31 (7d44c084, 1c37ff97). Causes found under load: L1-L5 |
| D3 | Re-saving a .docx open in Word gives a raw PermissionError, no file | Windows refuses the replace | branch 8c341605: saved beside it as "Name (2).docx", and the user is told |
| D4 | Arabic and other right-to-left text renders left-to-right | No bidi settings in docx or PDF | branch 43d0eb54: Word gets `w:bidi` on right-to-left paragraphs (headings, lists, cells), `w:rtl`/`w:bCs` on their runs and `w:bidiVisual` on right-to-left tables; make_pdf joins Arabic letters and orders each line for display (meshpool_harness/rtl.py; python-bidi when present), right-aligned, with a font that has the joined shapes. Still open: bold and italic inside a right-to-left PDF paragraph are dropped, and PDF bullets stay on the left |
| D5 | No images in docx | Markdown images ignored | branch 43d0eb54: pictures in the project folder are embedded, sized to the page; missing, web or outside ones are skipped and named in the reply |
| D6 | make_pdf LayoutError or bad markup comes through raw | Not caught | branch 43d0eb54: unreadable formatting becomes plain text for that paragraph; a part too large for any page is left out on one retry; the reply says why in plain words, and a second failure saves nothing |
| D7 | Markdown gate loops | No cap | branch 43d0eb54: the MD's check sends a document back at most 2 rounds per ask, then says it is done and lists what remains |
| D8 | convert_document can take about 600 s | Long LibreOffice timeout | branch 43d0eb54: one 240 s deadline for every attempt together (shared, kept and one-off LibreOffice), under the client's wait; a plain message when it runs out. Not a background job: a conversion is one call and the agent needs its file in the same turn |

## Data analysis

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| A1 | Stopped analysis delivers nothing | Partial results not kept | branch 10b1acdf: charts, tables and findings kept, marked not verified |
| A2 | "Meshpool cannot read" not caught | Case-sensitive check | branch 10b1acdf |
| A3 | Verbatim quotes rejected | The readability rule applied to quotes | branch 43d0eb54: quoted passages are taken out before the readability rule |
| A4 | Long sources cut at 200k chars | Hard cap | branch 43d0eb54: documents read in parts (40 pages of a PDF at a time) and joined, never cut (engines/data/sources.py) |
| A5 | Scanned quote sources unread | OCR never used for them | branch 43d0eb54: docread with OCR on; pictures are sources too |
| A6 | UTF-16 and cp1252 files unreadable | Only UTF-8 tried | branch 43d0eb54: docread.decode_text (byte-order mark, UTF-8, UTF-16, Windows-1252) |
| A7 | Arabic questions not split | "؟" not a sentence end | branch 43d0eb54: "؟" and the Urdu "۔" end sentences |
| A8 | Loop runs without a time limit | No wall-clock cap | branch a327bb96: the loop stops cleanly before MH_BUILD_ENDS_MONO |
| A9 | Transcript invalid after a crash | Written only in `finally`, truncated mid-line | branch a327bb96: whole JSON lines, and the conversation checkpointed after every turn |
| A10 | Windows picks the wrong Python | PATH lookup | branch 43d0eb54: on Windows `python`, `python3` and `py -3` in the analysis's commands run `sys.executable` |
| A11 | Chart labels in Arabic or CJK show boxes | Charts never checked; no font | branch 43d0eb54: engines/data/chartfont.setup() adds this computer's CJK fonts as glyph fallbacks (matplotlib 3.11 already draws Arabic with DejaVu Sans); the run is told to use it when the request or data has CJK text, and an answer whose last chart run warned of missing glyphs is rejected |
| A12 | Retry reuses a failed result | Result cached across the retry | branch 43d0eb54: a data analysis that ended without its checks passing is built again when asked again, by this server or one restarted since |

## LibreOffice deaths under load (soak, Dec 11)

`testkit/lo_soak.py` runs 5 chats and 320 conversions (deck renders, PDFs, PNGs, recalculations, conversions, the agent's `soffice`) inside a weak-laptop cgroup (2 cores, 3 GB). It uses big decks, a 9000x7000 picture, Arabic files, 20k-formula workbooks and three damaged files, with no chaos kills. It records every LibreOffice exit (rc, signal, peak memory, stderr, slot, profile, input) in the MH_LO_TRACE ledger and reads the cgroup's OOM kills. It was run in each of the three ways LibreOffice runs: one-off (the Mac and Windows default), shared (the Linux default) and kept session (MH_LO_RESIDENT). Before: the branch code at 10b2efc3. After: this change. Reports: `lo_soak.json` in each `--out` folder.

| Mode | Before: natural deaths | Before: other failures | After |
|---|---|---|---|
| one-off | 0 crashes. The damaged xlsx took 68-163 s and 427 MB per run, holding a slot. The agent's `soffice` exited 0 with no file | 3 runs "could not be loaded" (damaged inputs, no file) | 0 deaths, 0 incidents, 0 OOM kills, cgroup peak 2016 MB, 435 s (was 865 s) |
| shared | 1 shared LibreOffice abort (rc 134) | 5 shared-lost incidents; each op was delivered by the one-off fallback | 0 deaths, 0 incidents; one shared LibreOffice served every op; 378 s (was 911 s) |
| kept session | 10: 5 aborts (rc 134), 5 OOM kills (rc 137; the cgroup counted 9 kills, failcnt 243314) | 14 session-broken or session-stuck incidents, up to 7 soffice.bin at once against 2 slots | 0 deaths, 0 incidents, 0 OOM kills, failcnt 0, at most 2 soffice.bin |

Every op was delivered in all six runs; before, the fallbacks did it.

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| L1 | LibreOffice exits 0 with no file: "SfxBaseModel::impl_store failed 0x11b Io Abort". This is the "impl_store exit 0" crash, and the resend after every kept-session death | A run that dies leaves `.~lock.<name>#` beside the output, and the next save of that name aborts. The 0.0.31 clean-up of the lock covered one path only | branch (this change): the profile turns the document lock off (`UseDocumentOOoLockFile` false in QUIET_PROFILE), also in a profile the caller made (`lo_run.quiet_profile`). Test: a real LibreOffice run saving beside a stale lock |
| L2 | Damaged inputs: a cut-off docx, pptx or xlsx goes to LibreOffice, which either fails to load it ("could not be loaded", no file) or reads it as text: 68-163 s and 427 MB per run, holding a slot. Five in the soak | No check before LibreOffice | branch (this change): `lo_run.bad_input` refuses an empty file, an Office name that is not a complete zip, or a PDF with no header. CSV, HTML, cp1252, UTF-16 and old binary files still go through. One-off, shared and kept runs never start for it, and convert_document says the file is damaged and asks for an undamaged copy |
| L3 | The agent's `soffice` exits 0 when LibreOffice made nothing, so the agent goes on to read a file that does not exist | soffice_cli passed LibreOffice's exit code through | branch (this change): exit 1 with what LibreOffice said and which file was not written |
| L4 | LibreOffice aborts (SIGABRT, rc 134, "Unspecified Application Error", stack in libscfiltlo). This was every rc-134 death in the soak, shared and kept: 6 | An export filter of another module: qa.recalc sends "xlsx:Calc MS Excel 2007 XML", and LibreOffice opens by content, so a Writer document or text under a .xlsx name gets a Calc filter. Reproduced directly, also with --calc. The dead shared LibreOffice then left the lock behind (L1), and the one-off fallback failed too | branch (this change): `lo_run.wrong_module` refuses the pair before LibreOffice starts (Writer content with a Calc or Impress filter, and so on; text with a Calc filter only under --calc). The shared and kept paths never get such a pair. Test: a real qa.recalc of a CSV saved as .xlsx, with shared on |
| L5 | The system kills kept LibreOffice processes mid-conversion (rc 137, the cgroup's OOM killer): 5 deaths, 9 cgroup kills | Each chat's kept LibreOffice stood outside the 2 slots: 5 ran next to the one-off runs, and each grew to 1.0-1.5 GB after a few dozen documents. A start did not look at free memory | branch (this change): a kept session holds a slot for as long as it runs (`lo_run.take_slot`; none free means a one-off run, not a failure). It restarts between conversions past 800 MB (MH_LO_RECYCLE_MB), and so does the shared one. It gives up its slot after its conversion when another run waits for one (`slot_wanted`); without this, two kept sessions held both slots and the other chats waited out their 120-300 s. A start waits while the cgroup or machine has less than 450 MB free (MH_LO_NEED_MB) |
| L6 | Deaths that were never visible | The ledger recorded starts only, and the shared LibreOffice's stderr went nowhere | branch (this change): exit, timeout and stop lines with rc, signal, seconds, peak RSS, stderr tail, slot and inputs; the shared LibreOffice writes `office.log`, and its tail goes into shared-lost incidents |
| L7 | Not reproduced here: the M4 Mac "libc++abi: uncaught exception com::sun::star::uno" crash in a long-lived LibreOffice, and the ScInputHandler timer crash (S2) | Probably the Mac GUI plugin (0.0.30; --headless on every run since 0.0.31). The uno exception may be L4 (Calc filter on a non-Calc file) but this is not proven. The container has LibreOffice 24.2 on Linux, not the bundled 26.2 on macOS | open: the fallbacks still deliver the file. A crash after the output is written keeps the file; otherwise there is one retry in a fresh profile (lo_run), then the one-off path. The new exit lines (L6) will name the cause on a Mac. OpenCL and Skia are turned off in the profile as a precaution, without soak evidence |

## Real-model DCF and memo runs (Dec 11)

`testkit/dcf_memo_stress.py` sends "make me an X DCF and investment memorandum" through the real app with DeepSeek, inside the weak-laptop cgroup. The bar for each case: a DCF workbook and a memo every time, a memo that names the open points of a workbook that is not ready, no unrecovered incident, and a turn inside the hard limit.

| # | Failure | Cause | Status / fix |
|---|---|---|---|
| M1 | The reply stopped part-way and the turn ended with nothing (Autodesk, first run) | The provider's moderation ended the reply with a content-filter finish mid-task. Six replays of the same request through the gateway did not reproduce it, so it is not deterministic and cannot be fixed on our side | branch e321b0ff: a filtered reply after tool work is dropped and the model is asked to continue, at most twice; then the turn ends on what exists and says what is not finished. Tests: test_turn_limit.py (filtered reply retried; filtered again and again ends) |
| M2 | Capex ramped from 0.6% to 70% of revenue | The model passed capex_end=70, a whole-number figure where a fraction was expected, and nothing bounded it | branch ec3eada3: whole-number rates are read as percents; a capex_end above 3x the company's highest year and above 15% of revenue (40% capital-intensive) is set aside in one line and the build goes on; the same for long-run working capital. Tests: test_market_check.py (whole-number capex set aside, ceiling follows industry and history, whole-number rates) |
| M3 | DCF calls took 150-200 s and the stall watch raised agent/stall | Meshpool Work sets OFFICE_WAIT_S=280 and the background DCF wait used it in full, writing no progress | branch ec3eada3: a DCF call answers within MH_SLOW_WAIT_S (100 s) and writes a progress line every 10 s. Test: test_dcf_turn_bounds.py::test_a_dcf_call_answers_within_its_wait_even_when_the_server_wait_is_long |
| M4 | "dictionary update sequence element #0 has length 1", twice (CI Capital) | The model sent `answers` and `financials` as JSON text; those arguments pass through `**market` and skip the usual type fixing | branch d40085b4: object arguments sent as text are read as objects. Test: test_dcf_turn_bounds.py::test_object_arguments_sent_as_json_text_are_read_as_objects |
| M5 | No DCF for Oriental Weavers: "revenue was not read for the last year" twice | The 2023 annual report prints two pages per landscape sheet; the statements page has labels in its text layer and the figures as pictures, so it was classed as text with too few numbers and never read | branch ac9e7a2f: spread pages are found and each half read on its own; a text page with images, statement titles and few numbers is read as a scan; more EGX labels. Tests: test_scanned_spreads.py (real page fixture gives 2023 revenue 17,658,543,016) |
| M6 | One unread line ended the build, and the model's own financials were refused four times for their shape | The build raised on a missing last-year revenue; only one financials shape was accepted | branch ac9e7a2f: an earlier year with revenue is used and said on the Cover; no revenue at all gives one instruction to pass sourced financials; line-by-line and per-statement shapes and common field names are read. Tests: test_dcf_live_egx.py |
| M7 | Each filing was downloaded again on every call, saved as "(2)" copies | `_find_filing` and `_presentation` did not remember what they had fetched | branch ac9e7a2f: one record of URL and file per project; identical bytes reuse the file. Test: test_dcf_live_egx.py::test_the_same_filing_is_saved_once |
| M8 | CI Capital, a lender, valued with a whole-market FCFF | Its industry text matched no industry, so the default method was used | branch ac9e7a2f: financial firms are recognised; with book equity the excess-return model is used, without it the FCFF is marked indicative, first in the gate and on the Cover. Tests: test_dcf_live_egx.py (financial firm tests) |
| M9 | Oriental Weavers ran to the 25-minute limit | M5 and M6: the model kept looking for statements it could not get read | the hard limit held (X15) and the memo was delivered; M5 and M6 remove the cause |
| M10 | LibreOffice in the Mac Dock during a build, and a crash report from it | The model ran the user's own /Applications/LibreOffice.app by absolute path (steps 276 and 289 of the Edita log). The one crash from the bundled copy (ScInputHandler::DelayTimer) was the Excel kit's recalc macro | 4153f3b2: shell commands that start a system LibreOffice are rewritten to the bundled one or refused; f5ab1a7a: recalc converts without a macro or window. Tests: test_shell_system_libreoffice.py (66), test_kit_recalc_no_window.py |
| M11 | soffice processes left running after a build ended | Direct lo_run callers had no reaper, and signals skipped cleanup | 9fafc2dd: one guard per process, chained signal handlers, a startup sweep of meshpool-* profiles. Tests: test_lo_orphans.py (14). Mac M4 soak: 106/106 recalcs, 108/108 converts, 0 leftovers |
| M12 | Edita research missed the Morocco buyout (20.35% to 99.02%) and the Iraq joint venture | Research did not search for corporate actions or read IR newsrooms | 698f92a9: corporate search, IR newsroom following, event_reader feeding corporate_events and value_drivers. Tests: test_research_corporate.py, research bench 7/7 (fixtures by the same agent; a real-web held-out check is still open) |
| M13 | Both Edita real-model turns ended on HTTP 400 "rejected as invalid", five retries each | The gateway refuses a "[meshpool]" tag anywhere but at a message's start (deterministic, measured). The review loop's offer note added a second tag to the figures note | fc867c83: the offer note has no tag, outgoing copies keep only a leading tag, and a refused note is reworded, then replaced, instead of ending the turn. Tests: test_gateway_note_reject.py |
| M14 | Four good recalc results replaced with "[output withheld]" | On a 400 the recovery withheld tool outputs the gateway had already taken | fc867c83: only outputs added since the last accepted request can be withheld. Test: test_gateway_note_reject.py::test_a_refused_note_is_reworded_and_old_outputs_are_kept |
| M15 | "Can you make a DCF model ..." was cut off after 30 s with no workbook | The pace classifier read it as a quick question: it names no file format. The router moved it to a task, but the quick deadline was already set | fc867c83: asking to make a model, memo, deck or report is never quick, and a turn the router moves to a task loses the quick wrap. Tests: test_gateway_note_reject.py (deliverable never quick) |
| M16 | Research pack dropped with "'<' not supported between 'int' and 'str'" (unrecovered incident) | An undated finding gave a "" sort key next to integer years | fc867c83: undated findings sort last; other date keys are strings. Test: test_gateway_note_reject.py::test_undated_findings_do_not_crash_the_research_pack |
| M17 | The figures check called sourced figures unsourced ('20' from "20.9bn") | Digits inside link URLs were read as figures | fc867c83: link targets are blanked before figures are read. Test: test_gateway_note_reject.py::test_link_digits_are_not_figures |
| M18 | The chat footer said "all good" while three checks on the workbook had failed (Juhayna, rm6) | The footer counted only the checks still open in the review loop, not the checker's own failures | f3695ddb: failed checks count as open and the fold says how many. Test: test_gateway_note_reject.py (footer) |
| M19 | Juhayna rebuilt three times against an unreachable cost-of-debt floor | The reviewer judged the cost of debt against the risk-free cell, which already holds the equity-only country risk premium | 029f745d: the reviewer prompt judges the cost of debt against the government's own borrowing rate plus a company spread. Test: test_dcf_egx_rerun.py::test_the_reviewer_judges_the_cost_of_debt_against_the_governments_own_rate |
| M20 | An honest 29.5% Egyptian-pound cost of debt was refused | The agent-side range capped cost_of_debt at 25% while the engine accepts up to 50% | ff790d9c: agent ranges never wider than the engine's, cost_of_debt to 0.5. Test: test_rebuild_causes.py |
| M21 | Segment growth rates arrived as "[phone]%" placeholders (Edita) | The international phone redaction matched signed percentages such as +12.5 | ff790d9c: fewer than 8 digits, a following % or ., or a plain signed number is not a phone. Test: test_rebuild_causes.py |
| M22 | Two Edita build calls refused as invalid JSON | The model closed the arguments object one brace early and kept writing keys | ff790d9c: repair_arguments merges the keys after an early close; a cut-off call is still refused. Test: test_rebuild_causes.py |
| M23 | Edita built four times failing the same substance test ("value implies 3.3x EBITDA") | A rebuild cannot fix a method or a missing fact, and the stall rule only fires when the main figures stop changing | This commit: after two builds in a row failing the same substance tests on the same user message, the reply says stop and the next build is refused until the user gives new facts (MH_SUBSTANCE_REPEAT, default 2). Tests: test_rebuild_causes.py (3) |
| M24 | Edita's perpetuity kept today's full 9.71% Egypt country premium, giving a 28% WACC with no path down (user: 25-28% is realistic today, but the premium should fade) | Terminal WACC stepped down only the risk-free rate; the country premium was held at today's level forever | This commit: terminal_country_risk_premium. Each country's share fades to the lower of today and its own mean across Damodaran's January editions 2012-2026 (8+ editions, never raised), weighted by revenue mix; equity takes the premium fade, debt its default-spread share, both shown as Inputs rows with sources. A typed rate or MH_CRP_FADE=0 turns it off. Tests: test_crp_fade.py (13) |
| M25 | Calibration ranks read [2,2,...] on the sheet while Python ranked 1..7 | COUNTIF("<"&E) compares the value as text, losing precision | This commit: RANK(E,range,1). Test: test_valuation_insight.py::test_bridge_on_the_sheet_matches_python |
| M26 | The falsify check called "every low at or below its high" tie-by-construction once the values moved | Its tamper (x1.1+1) was too small to push a low past its high | This commit: an order check gets a large tamper up and down before it is called a tie. Test: test_crp_fade.py::test_every_integrity_check_still_fails_when_tampered_with_the_fade_on |
| M27 | Autodesk real-model run failed on two "unrecovered" tool incidents | The model called edit_office_file with no path; the server answered "Bad arguments" correctly, but raised it inside the TypeError handler, so the stdio server logged that TypeError as a crash | This commit: the bad-arguments reply is raised `from None` and the server does not log a suppressed context. Test: test_one_deck_per_ask.py::test_bad_tool_arguments_reach_the_model_and_leave_no_incident |
| M28 | "+44 20 7946 0958." at the end of a sentence was no longer masked (found by the full suite) | M21's fix treated any following "." as a decimal point, so a phone number ending a sentence read as a signed figure | This commit: only a "." followed by a digit continues a figure. Tests: test_audit_spend_pricing_fixes.py::test_redact_hides_every_kind_of_personal_data_and_keeps_the_rest, test_rebuild_causes.py |

## Not engine failures, also in the logs

- test_look_safety b1 (x2) and b2 fail in this container: the page check reports a frozen page. They fail the same way on the 0.0.31 commit, so they come from this container's browser, not from 0.0.32.

- uvx missing for the fetch MCP server.
- 14 agent stalls in the shell.
- 6 orphaned LibreOffice processes (0.0.31 kills its own on exit).
