# Reliability audit and fix plan (10 December 2026)

Evidence: the Autodesk build log (24 office engine exits in 80 minutes, 12 sheets jobs lost, 7 silent rebuilds), the two
Autodesk research packs, the Edita DCF workbook, the "Deck built" screenshot, and a code audit of every path they touch.
File references are to this repository at commit 39e6cf69. "Fixed" means fixed on branch claude/pensive-tesla-ba6o6n
(PR 98), not yet released.

The bar for every item: whatever the request (deck, document, workbook, analysis, valuation), a run ends within its
time budget in either a delivered file that passed its checks, a file clearly named and announced as a draft with the
failing checks listed, or a plain failure that says what is missing. Never a silent loop, never "done" for nothing.

## Issue list

### A. Builds die and loop (the hour with no output)

A1. The idle reaper killed the office engine mid-build. 0.0.30 made deck/workbook calls return after 30 s while the
build runs on in the server; the reaper (agent/mcp.py:1132) stops any server with no call in flight for 60 s. Every
build was killed 60 to 75 s after its call returned. This is the whole Autodesk loop: 24 exits, median gap 210 s
(30 s call + reaper + the agent's 3 min shell wait). Fixed for engine jobs (busy marker, agent/busy.py).

A2. Same hole for the slow scanned tools. dcf_from_scanned, read_financials and spread_from_scanned
(office_mcp_server.py:1877-1917) run outside the job table and take no busy marker, so they can still be reaped.

A3. A job lives only in the server's memory. Any server exit (crash, app quit, update, reaper) loses it, and disk_job
can only report "lost" (office_jobs.py:234-265). Nothing resumes it.

A4. No limit on lost rebuilds. The rebuild cap counts the in-memory job table (office_jobs.py:540), which is empty
after each restart, so it never trips. The "job is gone" reply tells the agent to start again
(office_mcp_server.py:675-678). Result: 7 automatic rebuilds that each died the same way.

A5. The agent has no proper way to wait. office_job_status blocks only 30 s (OFFICE_JOB_WAIT_S); there is no wait tool,
so the model sleeps in the shell for 3 minutes, which trips the stall warning 12 times and leaves the MCP server idle
(feeds A1/A2).

A6. No time budget. Nothing enforces the promised 10 to 30 minutes; a build that loops is never stopped and the user is
never told it is over budget.

A7. The deck card said "Deck built <1 s" for calls that built nothing. Fixed (chat.js).

### B. The request goes down the wrong path

B1. The Home box is finance-only. Its title, label and placeholder say "company name" (ui/strings/en.json:335-338), and
Enter always sends "Build a DCF valuation in Excel for {company}" (en.json:340, composer.js:433-439). Dropping any PDF,
xlsx or csv also starts a DCF (composer.js:411). The starter buttons are all banker tasks (app.js:1302).

B2. A US company never reaches the SEC route. dcf_from_scanned has an XBRL path (office_mcp_server.py:1300) but
_sec_statements refuses without a country or ticker (:1260) although sec_financials.ticker_for_name resolves
"Autodesk" to ADSK.

B3. The Home prompt's own wording defeats the company-name reader: "DCF valuation in Excel for X" does not match
office_intent.valuation_target (office_intent.py:154-174), so make_spreadsheet's valuation scaffold finds no company.

B4. The engine-first guards are off. _dcf_engine_first and _dcf_by_hand default to MH_DCF_ENGINE_FIRST=0
(core.py:8518, 8537); the redirect text never mentions the SEC route; core.py:1341-1343 is unreachable.

B5. Tools start on input they cannot use and crash. spread_from_scanned and dcf_from_scanned check only that the file
exists, then raise ValueError deep in the builder (scanned.py:805, 846). dcf_from_scanned then retries once with the
same empty input (:1448-1458) and returns a generic error, skipping the helpful _no_years_or text.

B6. No file-type check. web.fetch saves an HTML page as .pdf when the URL ends in .pdf (web.py:1137-1145, 1318-1327);
read_financials hands any file to PDFium (scanned.py:458-479). That is the "PDFium: Data format error".

### C. Wrong numbers presented as sourced

C1. Single-value guidance takes the first number after the metric word, across clauses: "$60m to revenue and $70m to
billings" became "revenue 70 to 70 m" (research_pack.py:574-578). No guard for acquisition-contribution sentences.

C2. "X as a percent of revenue" becomes revenue growth (line 587): SBC at 9% of revenue became "revenue_growth 0.09".

C3. "percent" matches the start of "percentage": a 3.5 percentage-point tailwind became growth (lines 522-524). The model
reader's verifier accepts a value if any number in the quote is within 0.05 (guidance.py:86-96).

C4. KPI regex has no word boundaries ("rpo" inside "purposes", "arr" inside "arrangement"), takes footnote markers
("(1)") as values, and reads "$1.2B" as millions (research_pack.py:635-651).

C5. GAAP operating margin is stored twice (non-GAAP pattern also matches GAAP, line 64).

C6. Guidance without a period anchors every year (_period_ok, lines 415-420); model guidance never sets a period, and a
revenue level is stored under revenue_growth (guidance.py:35, research_pack.py:1382).

C7. Broker count inflated (name variants, consensus rows and undated rows counted, bare "PT" matches inside words);
ratings counted from a different section, so 28 brokers versus 12 ratings.

C8. News and events are Google News redirect links, not the publisher URL (open_data.py:44-59).

C9. The pack's "passes" gate checks only counts (research_pack.py:300-313). The promised word-for-word quote check
(_quoted, line 440) is never called.

### D. Files delivered as finished when they are not

D1. Nothing blocks delivery. office_jobs.deliver copies any result (office_jobs.py:403-449) before the report is read;
dcf_from_scanned writes straight to the user's folder; a blocked release gate is a banner and a sentence
(scanned.py:3172-3185, office_mcp_server.py:1562-1566). Only a deck failing P14 gets a DRAFT name.

D2. A deck whose quality gate says "Not ready to send" still reports ok=True and "quality checks passed"
(forge/engine.py:1547-1549, office_jobs.py:875-879).

D3. In-sheet checks are not on the Checks tab. Only add_check rows feed MasterCheck; "Weights add to 100%"
(multiples.py:123), the market-check flags and the release gate are outside it, and qa.check reads FALSE only on sheets
named Checks (qa.py:96). The Edita workbook showed FALSE beside "All checks OK".

D4. Unread inputs become zero. Cash, NCI, associates and leases default to 0 (scanned.py:1455-1500); dividends since
year end default to 0 without joining the zeroed list (2639-2660). The gate rates this REVIEW, never BLOCK: the
bridge_unread BLOCK is dead because _release_gate never fills `unread` (scanned.py:2732).

D5. No plausibility stop. The Edita DCF came out at 164% above the market price with a stale balance sheet while newer
quarterly figures were available, and was delivered as a normal result.

D6. Documents: make_document saves to the final name and only advises the agent to fix flagged issues
(office_mcp_server.py:982-997). End-of-turn gate retries twice, then the file stays as is (core.py:6686-6747).

### E. Failures that leave no trace

E1. server_exit never says why. One generic message for reaper, app quit, client close and crash; no exit code, no
traceback; SIGTERM is logged twice (office_mcp_server.py:3524-3561); the client side logs no return code
(mcp.py:808-840, 1513-1520).

E2. Ten skills log "front matter is not valid YAML" at every start. The shipped copies are valid; the user's installed
copies are old versions whose hashes were dropped from REFRESHED_DEFAULTS (skills.py:210-298), and a test forces only one
hash per skill (test_cowork_scope.py:32-37). design-director and design-stack are not from this repo.

### F. Mac and LibreOffice

F1. soffice crashes: cause unconfirmed; needs the .ips crash reports. Fixed one known trigger: office kits launched the
raw bundled soffice with the app's Python environment (now through meshpool's launcher).

F2. LibreOffice icon in the Dock: LSUIElement is set since 0.0.29; cause of the remaining icon unconfirmed (likely a
path that opens LibreOffice.app other than the bundled one, or a launch outside the launcher).

## Fix plan

Each step ships with a test that fails on the old code. Order is by user impact.

Phase 1, builds never die or loop (A, E1)
1. Release PR 98 (reaper busy marker, kits launcher, honest deck card, DCF Summary currency and weights).
2. Busy marker around every slow tool (A2), not only engine jobs.
3. Run each build in its own process, detached from the MCP server, with a heartbeat in job.json; a restarted server
   adopts a live job instead of calling it lost (A3). disk_job then reports "running" correctly.
4. Disk-based circuit breaker: count lost and failed builds per chat and request from job.json; after one lost rebuild,
   stop and tell the user plainly what happened (A4). Change the "job is gone" text to stop telling the agent to rebuild
   blindly.
5. A blocking wait: office_job_status waits up to 100 s with progress lines, and the prompt forbids shell sleeps for
   builds (A5). The stall watch treats a waiting job call as activity.
6. Per-build time budget with a hard stop and an honest message at the budget (A6).
7. server_exit records the cause (reaper, quit, stdin closed, signal name, crash with traceback) and the exit code on
   both sides; one record per exit (E1).

Phase 2, the right path for any request (B)
1. Home box becomes general: "What should meshpool make?" A bare company name asks what to build (valuation, deck,
   profile, memo) instead of assuming a DCF; dropped files ask or infer from content, not extension. Starters cover
   more than banking (B1).
2. Resolve ticker from the name (ticker_for_name) before asking; US filers go straight to SEC XBRL (B2). Fix the
   valuation_target pattern for "X in Excel for Y" wording (B3). Turn the engine-first guard on by default and point it
   at the SEC route; remove dead code (B4).
3. Every tool validates input before it starts: refuse a non-statement or empty file with a clear message, no retry on
   the same empty input (B5).
4. Content sniffing on save and on read: a .pdf must start with %PDF-; HTML is saved and read as HTML (B6).

Phase 3, numbers that can be trusted (C)
1. Guidance reader: clause-bounded matching, reject contribution, ratio ("as a percent of") and percentage-point
   sentences, GAAP vs non-GAAP exclusive, period required or the row is marked undated and never used as an anchor,
   single values printed as single values (C1-C3, C5, C6).
2. KPI reader: word boundaries, skip footnote markers, B/M/bn/mn scales, several KPIs per sentence (C4).
3. Broker dedupe by canonical name, consensus rows kept apart, ratings taken from target rows (C7). Resolve news
   redirects to the publisher (C8).
4. Pack gate checks substance: quote check on, unit plausibility, conflicts, period coverage; "passes" only then (C9).
5. A regression corpus of real sentences (the Autodesk lines above and others) for each reader.

Phase 4, nothing unfinished is presented as finished (D)
1. One delivery rule for every engine: a blocked gate saves "<name> (DRAFT, not ready).ext", sets ok=False, and the
   chat card and reply say draft with the failing checks (D1, D2, D6).
2. Every in-sheet status cell is registered through add_check, and qa reads FALSE/ERROR on every sheet (D3).
3. Unread bridge inputs and dividends feed the unread list, which BLOCKs (D4). A value far from the market price or
   built on a stale balance sheet when newer statements exist is a BLOCK with the reason (D5).

Phase 5, housekeeping (E2, F)
1. Repair old installed skills: refresh any installed default whose front matter fails to parse and that the user did
   not edit after install; keep all historical hashes; test it (E2).
2. Mac: collect the crash reports and Dock evidence with the log command already given, then fix from evidence (F1, F2).

Phase 6, prove it (the acceptance bar)
1. Fault-injection soak: kill the office server, kill soffice, slow the model, drop the network and low-memory mode
   during deck, document, workbook, analysis and valuation builds. Pass means every run ends in one of the three
   allowed outcomes within budget.
2. Golden runs across use cases, not only finance: a sales deck, a board memo, a data analysis, a three-statement
   model, a US DCF from the name alone, an Egyptian DCF from a scanned PDF, and a request with a wrong file attached.
   Each run checks the delivered-file invariants: checks honest, no unread zero, currency consistent, gate status
   matches the file name and the reply.
3. Run the soak in CI on every release candidate; a release that fails it does not ship.
