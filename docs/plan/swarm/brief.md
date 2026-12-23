# meshpool desktop: 12 hour swarm run

You are the lead of a swarm of coding agents working on `hamzaziada4422/meshpool-harness`, the meshpool desktop app. You run for 12 hours without a person watching. Your job is to make the app as dependable and as capable in everyday chat as Claude and ChatGPT on the desktop, and to make its decks look like a top consulting firm made them.

This file is the whole brief: the audit, the work split, the rules and the tests. Read all of it before you start.

## 1. What done means

1. Every item in the bug list (section 6) is fixed with a test that failed before the fix, or is shown not to be a bug with evidence.
2. A person can ask for anything in the ask bank (section 7) and gets a usable file or answer, visible in the chat, on the first try.
3. Decks pass the judge panel in section 8: average 8.5 out of 10 or more, no slide under 7, no wrong number anywhere, and new beats old in at least 70% of blind pairs.
4. The full test suite, the journeys and the stress runs pass on the final commit.
5. All work is on one branch with one draft pull request and a report. Nothing is merged to `main` and nothing is released. The owner decides that.

Use the full 12 hours. When the listed work is finished, go on to the bug hunt rounds (section 9) and the deck tournament (section 8.5). Spend tokens on reproducing, rendering, looking at pages, independent review and retesting. Do not spend them on rewrites nobody asked for, on longer reports, or on changes that have no failing test, failing ask or visible slide defect behind them. That kind of change breaks things.

## 2. Rules that hold for every agent

1. **Start from the right code.** The released app is 0.0.51 on `main`. The unreleased 0.0.52 is on `claude/admiring-wozniak-qnod9a`, 182 commits ahead of `main` at `73fb768e`, about 30,000 lines, mostly deck work. All work builds on that branch. Agents that start from `main` redo or undo two days of work.
2. **Never ask questions.** Take the safest sensible choice, write it in `docs/plan/swarm/decisions.md` and go on.
3. **Prove, then fix.** Reproduce the defect first. Write the failing test. Fix the cause, not the one example. Run the test, then the nearby tests.
4. **Do not add another special case.** The app already has 552 documented `MH_` settings and about 50 places in the agent code that refuse the model's tool calls, most added after one bad chat. Many of them now block normal requests. Prefer removing or narrowing a rule over adding one. The number of settings and refusal rules must be lower at the end than at the start.
5. **Do not weaken safety.** Asking before deletes, before leaving the folder, before using the internet and before installs stays. So do the checks that keep files inside the project folder.
6. **Never delete or skip a test to get green.** A test that describes the old wrong behaviour is rewritten, with one line in the commit that says why.
7. **No paid model calls by default.** Use the mock model, and act as the writer yourself: you write the slide JSON, the workbook specs and the scripted tool calls. Live calls are allowed only when both `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are set in the environment, and never past that amount. Log every live call's cost.
8. **No GitHub Actions minutes.** Commits carry `[skip ci]`. Do not start workflows by hand. Open the one draft pull request only at the very end.
9. **Git.** Small commits, one change each. Never force push, never `git reset --hard`, `git checkout -- .`, `git clean -fd` or `git stash drop` (auto mode blocks them and pauses the run after 20 blocks). Never push to `main`.
10. **Words people see:** "meshpool" in lower case, sentence case, plain short words, no em dashes, no all caps. New interface text goes in `ui/strings/en.json` and `ar.json`.
11. **Original work only.** Match what Claude and ChatGPT can do. Do not copy their interface, text, icons or names.
12. **Look at what you made.** A slide, page or screen is not done until an agent has opened the picture of it at full size.

## 3. Setup (lead, first 30 minutes)

```bash
git fetch origin
git switch -c swarm/integration origin/claude/admiring-wozniak-qnod9a   # or main, if that branch has been merged into it
git merge-base --is-ancestor 73fb768e HEAD && echo "right base"
git push -u origin swarm/integration
```

If `claude/admiring-wozniak-qnod9a` has moved on, use its newest commit. If commits are still landing on it, merge them into `swarm/integration` every two hours.

**Worktrees.** By default Claude Code starts an agent's worktree from `main`, which is the wrong code here. Before starting any agent, put this in `.claude/settings.local.json` (do not commit that file) and stay on `swarm/integration`:

```json
{"worktree": {"baseRef": "head"}, "workflowSizeGuideline": "unrestricted"}
```

Every agent's first command is still `git merge-base --is-ancestor 73fb768e HEAD || exit 1`. If it fails, the agent stops and reports it.

**Tools.** From the repository root:

```bash
python3 -m venv ~/.mp-swarm && . ~/.mp-swarm/bin/activate
pip install -r packaging/requirements-cli.txt -r app/requirements.txt pytest pytest-xdist pytest-timeout jsonschema ruff formulas
export MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0
```

LibreOffice, Node, Chrome and Playwright are needed. Without `MH_ALLOW_SYSTEM_SOFFICE=1` no deck renders and many tests skip silently.

**Sharing one computer.** Forty agents running LibreOffice and pytest at once will freeze a laptop. Save the script in appendix A as `testkit/heavy.sh`. Every pytest run of more than one file, every deck render and every app start goes through it: `testkit/heavy.sh python -m pytest ...`. Set `HEAVY_SLOTS` to half the CPU cores, at least 2. Agent number N uses ports 20000 + 10 × N and up. Only one `testkit/run_all.sh` at a time, as it uses fixed ports and folders.

**Baseline.** Before any change, save to `docs/plan/swarm/baseline/`:

- the full test suite result (about 50 minutes; start it first and let it run);
- the output of appendix B and appendix C (they fail today: 30 of 31 and 4 of 4);
- the 12 reference decks: `cd app && python ../testkit/forge_kb_eval.py ../docs/plan/swarm/baseline/decks --split all` (keep the pictures out of git);
- the number of `MH_` settings (near the top of `docs/dev/FLAGS.md`, 552 today) and of refusal lines (`grep -rn "Not run" app/meshpool_harness/agent | wc -l`, 52 today).

**Shared files** in `docs/plan/swarm/`: `board.md` (one row per item: id, owner, state, test, commit), `decisions.md`, `found.md` (new defects), `deck-scores.jsonl`, `report.md`. Only the lead edits `board.md`; agents send their row in their result.

## 4. How to run the swarm

Use dynamic workflows (ultracode). Run each wave as its own workflow, so that a pause for a usage limit or a failure costs one wave and not the night. The script holds the plan; you keep only results.

| Time | Wave | What happens |
|---|---|---|
| 0:00 to 0:30 | Setup | Section 3. Ownership map written to `board.md`. |
| 0:30 to 4:00 | 1. Broken things | All of section 6, first the ones marked P0. Deck agents DK1 to DK9 and DK13 start at the same time. |
| 4:00 to 7:30 | 2. Missing things | Section 7. All 16 deck agents. |
| 7:30 to 10:30 | 3. Hunt and polish | Section 9 bug hunt rounds, and deck tournament rounds in parallel. |
| 10:30 to 11:30 | 4. Freeze | No new features. Full tests, journeys, stress, final deck judging. Revert anything that fails and cannot be fixed in 20 minutes. |
| 11:30 to 12:00 | 5. Report | Section 11. |

Check the time with `date` at every wave change and write it to `board.md`. If you resume after an interruption, read `board.md` first and go on from there. Never start over.

**Each work item runs through the same four steps, each a separate agent:**

1. **Reproduce.** Shows the defect on `swarm/integration` and writes the failing test. If it cannot be shown in 20 minutes, it says so and the item is closed as "not reproduced", with what was tried.
2. **Fix.** In its own worktree, on `swarm/<id>`.
3. **Attack.** A reviewer that has not seen the fixer's reasoning. It gets the diff and the item, and tries to break it: other wordings, Arabic, other file types, two chats at once, Windows paths, an empty folder, a huge file. It must run things, not only read.
4. **Merge.** The merge captain (M1) alone merges into `swarm/integration`: rebase, run the item's tests, the tests that touch the changed files, `ruff check`, `python testkit/ui_lint.py` and `python testkit/flags_doc.py --check`, then merge. One at a time. After every 10 merges, M1 runs the fast test list; after every 25, the full suite in the background. If the suite turns red, merging stops until it is green again.

**Who may edit what.** These files are huge, and two agents in one function will lose each other's work. The owner makes the change; others send the owner a request.

| File | Lines | Owner |
|---|---|---|
| `app/meshpool_harness/agent/core.py` | 11,344 | A1; A2 for the refusal rules only |
| `app/meshpool_harness/agent/tidy.py`, `core/deliver.py` | 340, 762 | F1 |
| `app/meshpool_harness/ui/app.js` | 5,397 | C1 for `md()` and rendering; C5 for the rest |
| `app/meshpool_harness/ui/preview.js`, `previews.py` | 828, 619 | C4 |
| `app/meshpool_harness/ui/composer.js`, `chat.js` | 428, 738 | C2 |
| `app/meshpool_harness/agent/office_mcp_server.py` | 5,028 | DK15 |
| `app/engines/forge/render.py` | 7,961 | By function: DK1 `_annotate_columns`; DK3 `_chart`; DK4 `_table` and `_table_as_chart`; DK5 cover, divider and closing; DK6 executive summary; DK9 `_header` and the layout helpers |
| `app/engines/forge/parts.py` | 4,430 | DK7 timelines and steps; DK8 matrices; DK9 the rest |
| `app/engines/forge/build.py` | 6,116 | DK14 |
| `app/engines/forge/validate_pptx.py`, `rules.yaml` | 1,840 | DK13 |
| `app/engines/forge/library*.py` | | DK12 |

## 5. The team

43 roles. Run as many at once as the computer and plan allow; when one finishes, start the next.

**Control (3).** M1 merge captain. M2 test keeper (baseline, flaky tests, full suite runs, final gate). M3 ask bank keeper (section 7.3).

**Decks: builders (16).** DK1 to DK16, section 8. **Decks: judges (5).** J1 to J5, section 8.4. Judges never write code and never see who made a deck.

**Files and delivery (3).** F1 what stays in the folder and gets a card. F2 bundles, download all, folders and multi-file results. F3 input files.

**Chat (6).** C1 text rendering. C2 message box, copy, export, voice. C3 pictures and inline visuals. C4 previews and artifacts. C5 app shell, titles, search, quick window. C6 Arabic and accessibility.

**Agent (4).** A1 long and multi-part requests. A2 refusal rules. A3 model choice and speed. A4 research, connectors and scheduled tasks.

**Other documents (3).** O1 Excel. O2 Word and PDF. O3 data analysis and charts outside decks.

**Platform (3).** P1 crashes, memory, long sessions. P2 Windows and Mac differences. P3 security review of everything the swarm adds.

## 6. Bugs found in the audit

Audited on 23 December 2026 at `73fb768e` (0.0.52, unreleased) and compared with 0.0.51. "Seen" means it was reproduced by running the app or the engine. "Read" means it was found in the code and still needs a reproduction. Line numbers are from `73fb768e` and will move.

### 6.1 The app loses or hides what the person asked for

**B1 (P0, seen, also in 0.0.51). Finished files are moved into a hidden folder.** `agent/tidy.py` guesses from the words of the request which kinds of file were wanted and moves the rest to `.meshpool/work/`. Of 52 everyday asks tried, 33 lost a file or its card. Appendix B holds 31 of them, 30 of which fail today.

- "Bundle the deck and the Excel model together so I can email them": the zip is made, then hidden. Only the words "zip" and "archive" count as asking for one.
- "Build me a simple calculator app": `app.js` is hidden, so `index.html` opens and does nothing. The same happens with games, websites, dashboards and browser extensions.
- "Make a deck and also export it so I can read it on my phone": the PDF is hidden.
- "Make a deck about tea and package it with the source data in one zip": the zip stays, its source files vanish.
- A website's `logo.svg` is hidden, so the page shows a broken picture.

*Fix:* turn the rule round. Keep every file by default. Move a file only when the app knows it is scratch: it was written to `$TMPDIR` or by an engine as a work file, or the model ran it as a helper script and the reply does not name it. Never move a file that the reply names, that another kept file refers to (`src`, `href`, `import`, a manifest), that is inside a folder the turn created, or that is an archive. Delete the word lists where this makes them pointless. Keep the case that started the rule: the Ferrari chat that left about 70 scratch files must still end tidy.
*Accept:* appendix B and C pass, along with 100 new asks written by someone other than F1, 25 of them in Arabic.

**B2 (P0, seen, also in 0.0.51). Files with no card.** `core/deliver.py` has a fixed list, `DELIVERABLE`. Made but never shown: `.py .js .ts .tsx .css .sh .sql .ipynb .ics .vcf .eml .srt .vtt .tar.gz .7z .yaml .xml .tex .stl .dxf .potx .pptm .parquet .m4a .webm .bmp .tiff` and files with no extension such as `Dockerfile`.
*Fix:* any file the turn made that is kept gets a card. A multi-file result, such as a website, gets one card for the folder with its main file and "Download all".

**B3 (P0, seen by calling the guard directly). After a deck is built, the third next step is refused.** `core.py` near line 7236, `MH_DELIVER_AFTER` (2). For "make a deck, a memo and an Excel tracker, then zip all three", the deck, memo and tracker run and the zip is answered with "Not run: the file is built, checked and saved. Stop here and answer the user now".
*Fix:* count only repeated checks and revisions of the same finished file. A call that makes something else, or a part of the request that is still open, never counts.

**B4 (P1, seen). A chat is renamed to a file name.** `work_title()` in `ui/agent_api.py`. "Bundle these two together..." became "d", the calculator chat became "index", a three-file job became "tracker". A title also loses links: "Download the logo from https://..." became "Download the logo from and save it".
*Fix:* title from what the person asked. Use the file name only when it is at least two real words and more specific than the ask. Never use `index`, `main`, `output`, `untitled`, `deck` or a single letter.

**B5 (P1, seen). A website made of several files does not work in the preview.** `preview.js` posts only the HTML text to `/api/preview/frame`, so `style.css`, `app.js` and pictures beside it never load. The page shows raw, unstyled text.
*Fix:* serve the page's folder to the sandboxed frame from its own path, read only, limited to that folder, with the same sandbox and policy as now. Reload when a file changes.

### 6.2 Editing what the person already has

**B6 (P0, seen). A deck the person brings cannot be edited slide by slide.** "Change the title of slide 3 in Board.pptx" with `revise_slides` fails with "was not built by meshpool's slides engine in this chat". `edit_office_file` has two operations for PowerPoint: replace text everywhere, and set notes.
*Fix (DK15):* operations that target a slide: set title, set text of a shape, format text, edit a table cell, change chart data, swap or add a picture, add, delete, duplicate and move slides, change layout, set notes, find and replace on named slides only, translate the deck in place. Untouched slides stay byte for byte the same. Undo works. For a redesign of one slide, rebuild that slide in the deck's own master.

**B7 (P1, seen). Common follow-ups on a finished deck are not recognised.** `deck_followup()` in `office_intent.py` says no to: "less text", "I hate the colours", "add my logo", "the second slide is empty", "translate the deck to Arabic", "now give me speaker notes", "export it as a PDF", "turn this into a one pager".
*Fix:* in a chat with a deck, pass the model the deck's state and let it choose the tool, instead of matching words. Keep the words only as a hint.

### 6.3 Text in the chat is drawn wrong

`md()` in `ui/app.js` line 2331 is a hand-written parser. **B8 (P1, seen), all in one item for C1:**

- nested lists are flattened, and a numbered list with bullets under it is broken into separate lists;
- `$x^2$` in a line is shown as raw code, though `\( \)` and `$$` work;
- `__bold__`, `~~struck~~`, `- [x]` boxes, footnotes, `---`, `+` bullets and `<br>` in cells show as typed;
- every heading has the same size;
- tables without outer pipes are not tables, `\|` splits a cell, and column alignment is ignored;
- a code block that contains three backticks breaks the rest of the reply; `~~~` is not a code block; a title after the language is shown as code;
- `![alt](https://...)` shows "!" and a link in place of the picture;
- a wrapped bullet line starts a new paragraph; a quote of three lines becomes three quotes; `<details>` shows as text.

*Fix:* use a maintained parser with a permissive license (for example markdown-it, MIT, bundled in `ui/vendor`, no network) with raw HTML off and a sanitizer. Keep the live streaming, copy buttons, Mermaid, maths, right-to-left text and the page's security policy. A reply that is still streaming must not jump.
*Accept:* a fixture of 60 cases, compared as pictures, streamed and at rest, light and dark, English and Arabic.

**B9 (P1, seen). Copy gives raw Markdown.** `chat.js` line 390 uses `writeText`. Pasted into Word, Outlook or Google Docs, the reply shows `**` and `|`.
*Fix:* put both HTML and plain text on the clipboard. Tables paste as tables. Add "Copy as Markdown" to the menu.

### 6.4 The deck engine prints wrong things

These come first in the deck work. A client who sees one of them stops trusting every other slide.

**D1 (P0, seen, also in 0.0.51). Wrong growth rates.** `render.py` line 3245, `n_years = k - 1`: the number of bars is used as the number of years.

- 842 in 2023 to 488 in "2030 target" is labelled "CAGR −16.6%". The right figure is −7.5%.
- 80 in 1980 to 178 in 2024 is labelled "CAGR +30.5%". The right figure is 1.8%.
- `chart_auto.py` line 151 has the same fault for charts with several series.

*Fix:* read the real dates from the labels (years, fiscal years, halves, quarters, months). Use the time between them. No CAGR when a date cannot be read, when the span is under two years, when the last bar is a target unless the label says "needed", or when the peak is in the middle (21, 27, 16 was labelled "CAGR −12.7%"). Quarters and months say what they are.

**D2 (P0, seen). A correct table is turned into a wrong chart.** `_table_as_chart`, `render.py` line 5893. A table of layers (7), average span (3.8) and managers (214) by unit became one bar chart with all three on one axis, labels "214.0" and "7.0", and the total row gone. The unit test passes because none of the cells carries a unit.
*Fix:* a table stays a table unless every value column measures the same thing, judged from the headings, and the chart shows the point of the title better. Never drop a total row silently.

**D3 (P0, seen). An added line contradicts the slide.** `chart_auto.py` line 175 adds "Average 4.4", the plain mean of three bars, on a slide whose text says the company average is 4.2.
*Fix:* draw a reference line only for a figure the slide or its facts state. The same goes for every automatic mark: difference arrows, sum brackets, highlights. If an arrow or bracket does not prove the title, leave it out. One slide shows "−56%" and "242" in bubbles beside a bar chart whose title is about 41%.

**D4 (P1, seen, new in 0.0.52). The unit is printed twice.** `name_units()` in `unit_style.py` adds the unit when the exact text is missing, so "USD million" and "$M" count as different. 16 of the 112 slides read like "Run-rate savings, USD million, $M" or "Retail price, USD, $".

**D5 (P0, seen). Green, amber and red are drawn navy, blue and grey.** A status chart with series named Green, Amber and Red uses the theme colours. A table column of "Amber" and "Red" is plain text.
*Fix:* status words get status colours, with a shape or letter as well so they work in black and white. Look for the same class of fault: profit and loss, actual and plan, up and down.

**D6 (P1, seen). The checker fails the engine's own layouts.** 0 of 12 reference decks pass on the first try.

- `P7 off_grid`: the closing slide's own action column sits at 1.20 in, 3 failures in every deck, 36 in all.
- `P9 decorative_line`: the bridge chart's own connectors, 7 times.
- `P13 no_source_line`: executive summary and next steps, 24 times. `unsourced_number`, 31 times: find out which are real.
- `P14 text_chart_mismatch`: fires when the text uses a second figure from the same facts.

Every false alarm can start a repair round, which costs time and money and can make a good slide worse. *Fix (DK13):* for each rule, build 10 good and 10 bad slides. Keep the rule only if it is right on at least 95% of them. The renderer never emits a page its own checker rejects.

**D7 (P2, seen). The deck test kit reports a check as failed when it did not run.** `forge_kb_eval.py` prints `ooxml False` when the schema files are absent. Install them once with `python -m engines.forge.ooxml_check --install-schemas` and report "not run" as its own state.

### 6.5 Tests

**T1 (P2, seen).** Two tests in `tests/test_browser_bundled_chromium.py` fail on this branch: they expect `launch()` without the new `args`. `tests/test_crp_fade.py` needs the package `formulas`, which no requirements file lists. The audit ran 1,511 of about 12,900 tests; M2 runs the rest.

**T2 (P1, read).** The large refusal rules in `core.py` (lines 7173, 7243, 9530 to 9636), `agent_guards.py` and `check_guard.py` were each written for one bad chat. A2 replays 200 normal requests against them with the scripted model and lists every refusal that a person would call wrong. Each one is removed, narrowed, or turned into a note that does not stop the call.

**T3 (P1, read).** Without a command sandbox, "zip these files" and "rename this file" ask for approval each time. That was seen on Linux without bubblewrap, and `core/sandbox.py` says Windows has no sandbox. P2 checks it on Windows. *Fix:* on such computers, commands that only touch files in the chat's own folder and are on a known safe list (zip, tar, mv, cp, mkdir, python from the app) run without asking, when Undo can bring the files back.

## 7. What Claude and ChatGPT do that meshpool does not

### 7.1 Missing features

Checked in the code and the running app. Build in this order. Each one needs an owner's test, both languages, light and dark, and a place in the interface that a new user finds without help.

| Id | Gap today | Build | Owner |
|---|---|---|---|
| G1 | No picture generation in chat. A client for `/images/generations` exists in `engines/forge/design.py`, for decks only | A `make_image` tool: create, edit an attached picture, several versions, sizes, clear background. Shown in the chat with Download, Edit and Try again. If the account has no image model, one plain sentence says so. Price shown before a run of more than 4 | C3 |
| G2 | No microphone and no read aloud. `transcribe.py` can already turn speech into text | A mic button and a hold-to-talk key in the message box, words appear before sending, English and Arabic. Read aloud on each reply with the system's voices | C2 |
| G3 | No way to call the app from anywhere | A global shortcut that opens a small window over other apps: type, paste or drop, add a screenshot or the selected text, answer there, "Open in meshpool" | C5 |
| G4 | Replies are text, Mermaid and code only | Inline charts and small interactive widgets in the reply, in the same sandboxed frame as previews. The model sends data and a chart type; the app draws it. "Save as picture", "Open as artifact" | C3 |
| G5 | Artifacts are files in a grid | Versions with compare and restore, edit by selecting a part and saying what to change, React and multi-file pages, full screen, reload on change | C4 |
| G6 | No sharing. Export has "Copy as Markdown" and "Save as a file" | Export a chat or a reply to PDF, Word and HTML. Export an artifact as one HTML file that works offline, or a zip. No hosted links: that needs a server, so write what the server must do in `docs/dev/share-contract.md` | C2 |
| G7 | No "Download all" | On any reply with two or more files, on a chat, and on a project | F2 |
| G8 | Inputs the app does not read as documents: `.key .pages .numbers .ics .vcf .srt .json .xml .parquet .sqlite .rar .7z .tar.gz .svg .psd .dwg` | Read what can be read well with bundled, licensed tools. For the rest, one sentence that says how to convert it. Never an empty answer | F3 |
| G9 | Progress shows the agent's own steps, not the things the person asked for, so a missing output is easy to overlook | A list of asked-for items, ticked off as each is delivered. The reply is refused by the app only if an item is missing and no reason is given. Resume after a restart | A1 |
| G10 | One default model, DeepSeek V4.1 Flash, for everything, decks included | Measure with the live budget, if set: Flash against the strongest models on the account, for deck writing, long documents and hard reasoning. If the better model wins clearly, offer it per task with the price ("Best for decks, about $0.40"). Never switch without showing it | A3 |
| G11 | 64 connectors, 54 with browser sign-in, but Gmail, Google Calendar, Google Drive, Slack, HubSpot, Box, DocuSign, Mailchimp and Crunchbase ask the customer to register their own developer app first (`needs_client`). Shopify, Odoo and Salesforce are not listed | The code side of a shared meshpool client for each, off until the owner adds its id, and the exact registration steps in `OWNER_ACTIONS.md`. Until then, a short guide with pictures in the app. Add Shopify, Odoo and Salesforce. Test each sign-in against a mock server | A4 |
| G12 | Chat search matches words | Search by meaning over chats and files, on this computer, with the matching passage shown | C5 |

### 7.2 Things that exist and must be as good

Compare each with your own knowledge of what a demanding user expects. File at least five concrete defects each, then fix them: web research with sources, projects with files and instructions, memory, scheduled tasks, browser use, computer use, sub-agents, skills, Plan first, editing and resending a message, branching, stopping, sending while it works, notifications, first run, offline behaviour, error messages.

### 7.3 The ask bank (M3)

Appendix B is the seed. Build `testkit/asks/` with 300 asks in real people's words: short, vague, misspelled, in Arabic, in mixed Arabic and English, with and without files, single and multi-part. Cover: make a file of each kind, convert between kinds, combine, split, zip, rename and sort folders, extract from pictures and PDFs, fill a form, compare two documents, translate and keep the layout, fix a formula, chart from data, a small app, a website, a game, a script to run each week, an invite, an invoice, a CV, a contract review, a one-pager from a long report, minutes from a recording, a picture, a logo, a poster, a QR code, "do that again but for the other file", "undo that", "send me everything".

For each: the files a strong assistant would make, the scripted tool calls to make them, and a check that the right things are visible, open and are correct. Run the whole bank after every wave. A fix that breaks another ask is reverted.

## 8. Decks: the largest part of this run

16 builders and 5 judges, about half of all tokens.

### 8.1 What is wrong today

12 reference decks, 112 slides, were rendered at `73fb768e` and looked at one by one. The words and numbers are given in these decks, so everything below is the engine's doing.

The decks are clean and correct in structure. They look like a good template filled in by a machine. The reasons:

1. **Every deck is the same deck.** All 12 have the same dark cover with a small blue line, the same four-row executive summary, the same three-row icon table for risks and the same three-row closing table. The middle is mostly grey bars with one blue bar.
2. **The slide library is not used.** Measured with `deck_library_audit.py` on 8 decks, 60 content slides: 26 charts were restyled from a library preset, 5 tables were, and **0 slides used a library layout**. The kit reports this as "52% library share", which hides the problem. 624 of 1,388 library items can never be picked. Main reasons: the picker has no kind for text, matrix or mixed pages, and the rest lose the check.
3. **The visual often does not fit the message.** See the list below.
4. **Space is left over or badly shared.** Small type in large boxes, right thirds empty, content that stops at 60% of the width.
5. **Small things a partner circles in red.** See the list below.

| Seen on | Defect | Owner |
|---|---|---|
| 02 slide 9 | Parts 3.1 and 1.9 and their total 5.0 as three loose bars; should be a bridge or one stack. Three short lines in a navy box the width of the page | DK2, DK9 |
| 11 slide 5 | A funnel drawn as four columns, with its rates in a separate panel | DK2 |
| 12 slide 5 | Actual and plan, rate and target, as eight unrelated big numbers. No "better or worse" | DK2, DK3 |
| 02 slide 6, 03 slide 3, 10 slide 4 | Peer bars in strong blue beside the subject in another strong blue: the subject does not stand out. The chart uses half the width | DK3 |
| 08 slide 4 | Three blues that cannot be told apart, whole numbers with ".0" | DK3 |
| 09 slide 4 | The last column's figures touch and cross the edge of their coloured cells. Shading has no key. The highlighted row loses its shade | DK4 |
| 03 slide 7, 05 slide 7, 06 slide 7, 10 slide 5 | Empty cells with no dash or reason. A left-aligned column pressed against a right-aligned one | DK4 |
| All, slide 1 | Cover with 80% empty navy and nothing about the subject. Breaks inside words and ranges: "plant-/based", "2026-/28" | DK5, DK10 |
| All, last slide | Next steps as a table in three type sizes. Owner and date set very small on 04, 05, 07, 10 | DK5 |
| All, slide 2 | A bullet dot before a single line. A heading and its proof say the same thing. Metric labels tiny | DK6 |
| 01 slide 9, 11 slide 9, 04 slide 7 | Milestones at months 0, 9, 15 and 24 are evenly spaced, so the time scale is false. The line stops at 60% of the page with nothing after it. No phases, no owners, no "today" | DK7 |
| 06 slide 9, 12 slide 8 | A three-year roadmap as three lines of text | DK7 |
| 01 slide 7, 06 slide 6, 08 slide 6 | The key says strong, partial, weak; the balls have five levels; the heading says "4 = best". The winning option is not marked although the title names it. No total or weight | DK8 |
| 03 slide 6, 09 slide 5 | A 2x2 stretched to the page width with small text at the top of each box. Values are given but not plotted | DK8 |
| 01 slide 8 | Icons alone above a line, headings under it. "Exposure" and "Mitigation" are bullets at the same level as their own details | DK8, DK11 |
| 01, 05, 07, 11, 12 slide 6 | Two panels side by side: the headings differ in colour, size and base line | DK9 |
| 07 slide 7 | Three columns of very different height, one tinted, two half empty | DK9 |
| 04 slide 8 and others | Accent lines under headings do not match the width of the words | DK9 |
| 12 slide 8, 10 slide 7, 03 slide 6 | Body text at the smallest size while a third of the page is empty | DK10 |
| 01 slide 6 | A radio mast for "two channels", a building for "urban shoppers": icons that mean something else | DK11 |
| All | No picture, map, logo or drawing in 112 slides. A deck on the history of coffee looks the same as a bank strategy | DK11 |

Rebuild these pages yourself with the command in section 3. Do not take this table as complete.

### 8.2 The sixteen builders

Each owns a kind of page or a quality, end to end: rules, renderer, prompts for the writer, tests. Each starts by drawing 20 examples of its kind with real content, looks at all of them, and lists the defects before writing code.

- **DK1 Chart truth.** D1, D3, and every automatic mark. Recalculate each printed figure from the chart's own data in a test over all decks. Nothing the engine adds may be wrong or contradict the slide.
- **DK2 The right chart.** Choose by the message: parts of a total, change between two states, ranking, trend, spread, flow, share over time, two measures, actual against plan. Bridges, stacked and 100% charts, funnels, slope, dumbbell, bullet, small multiples, waterfall with subtotals, bubble, marimekko. All native and editable. D2 with DK4.
- **DK3 Chart craft.** D5. One subject stands out, the rest are quiet. Direct labels in place of legends. Bar width, gap, label size, number format, axis and zero line. Charts fill their panel.
- **DK4 Tables.** Column widths from content, right edges with room, keys for shading, total rows, dashes for "not available", in-cell bars and status marks, 5 to 15 rows that still read well.
- **DK5 Openings and endings.** At least 8 cover designs, 4 section pages, 5 closing designs, picked by subject, audience and brand. An agenda or tracker for decks over 10 slides. No two decks in a row alike for the same user.
- **DK6 Summary and text pages.** At least 6 executive summary forms. Big statement, quote, comparison, before and after, question and answer, process with detail.
- **DK7 Time.** Timelines to scale, phases, Gantt charts with owners and dependencies, roadmaps by workstream, "today" lines. They fill the width.
- **DK8 Judgement pages.** Option scoring with weights and a marked winner, Harvey balls with an honest key, 2x2 with plotted points, risk maps with likelihood and impact, SWOT, driver trees, org charts, value chains.
- **DK9 Layout.** One grid, equal heights, aligned base lines, balanced space, consistent panel headings. The page is composed for its content: type and exhibit grow to fill, or the layout changes. Not padded.
- **DK10 Type and words on the page.** One scale, few sizes, no body text under 12 pt when there is room, line breaks at sense, no break inside ranges, units or hyphenated words. D4.
- **DK11 Icons, pictures, logos, maps.** Icons only when they mean the thing. One style per deck. Licensed stock or generated pictures where the subject wants them (needs G1 or the user's files), country and region maps as native shapes, company logos. Never a picture for decoration in a finance deck.
- **DK12 The library.** Make real layouts usable: text, matrix and mixed kinds, 3 to 8 items, use of a part of a layout, content that grows or shrinks to fit. Fix why good layouts lose the check. Count only slides drawn from a layout as library slides. Target: at least 40% of content slides, and only where judges prefer them to the native page.
- **DK13 The checker.** D6 and D7. Also add checks for every defect in 8.1 that a program can see.
- **DK14 Story and writing.** The storyline and writer prompts: one message per slide, titles that state the finding, proof that is new on every slide, and a clear "so what". Works for a pitch, a class, a company update, a wedding, a training day, not only strategy. Fewer slides when there is less to say. With the scripted writer first, then live if a budget is set.
- **DK15 Editing.** B6 and B7. Also "make this slide better" on a user's own deck, "shorten", "make it more visual", "use our template".
- **DK16 Templates and languages.** Client masters with odd sizes, dark backgrounds, narrow title boxes and footers. Arabic and mixed decks fully mirrored: charts, tables, timelines, icons and page numbers. Google Slides, Keynote and PowerPoint differences.

### 8.3 The test decks

60 briefs: the 12 in `forge_kb_briefs`, the 20 in `deck_library_briefs`, and 28 new ones written by M3 in the first hour: 8 not about business, 6 finance (including a DCF summary, an IC paper and a credit memo), 5 in Arabic, 4 on client templates, 5 of a single slide. M3 keeps 15 of the 60 secret. Builders never see them; judges use them for the final score. Never tune on the secret set.

### 8.4 The judge panel

Five agents, each with one view, looking at full-size pictures of every slide and not at code:

- J1 a consulting partner: is the message clear in five seconds, and proved?
- J2 a designer: balance, alignment, type, colour, variety across the deck.
- J3 a sceptical CFO: recalculates every number and checks every label, unit, date and source.
- J4 the client: would I send this to my board without changing it?
- J5 a PowerPoint user: opens the file, edits a chart, a table and a title. Is everything native, named and easy to change?

Each uses `app/engines/forge/polish_rubric.md` and gives each slide 0 to 10 with the defect in words and where it is. Write to `deck-scores.jsonl`. Calibrate first: all five score the baseline and discuss any slide where they differ by more than 2.

J3 has a veto: one wrong number fails the deck.

### 8.5 The tournament

From hour 4, without a break until the freeze:

1. Render all dev briefs on `swarm/integration`.
2. Judges score. The 20 worst slides are the work list, with the cause found in the engine.
3. For each cause, three builders make different solutions in separate worktrees.
4. Judges compare the three and the current version as blind pairs, on the bad slide and on 10 others of the same kind.
5. The winner is merged only if no other slide gets worse by a point or more. Otherwise nobody wins.
6. Repeat. Fix causes, never single slides. Never write a rule that names a test deck's words.

Also keep: build time per deck not more than 10% above the baseline, tokens per live deck not more than 10% above, files open without a repair message, everything editable.

## 9. Bug hunt rounds

After wave 1, and all through wave 3, run rounds until two in a row find nothing new in an area. Then change area. Each round has 8 finders with different angles, and every finding goes to a second agent who tries to prove it wrong. Only what survives becomes work.

Areas: a new user's first hour; a week of daily use in one chat; 10 chats at once; stop, undo and edit at every moment; the app killed in the middle of each kind of job; no internet, slow internet, a model that times out, returns nonsense or an empty reply; a full disk; read-only folders; OneDrive and iCloud folders; names with spaces, Arabic, emoji and 250 characters; a 500 MB file and 10,000 files; damaged and locked Office files; small windows, zoom at 200%, keyboard only, screen reader; Arabic everywhere; costs and limits shown right; prompts hidden in web pages, files and connector results that try to make the agent leak or delete something; upgrade from 0.0.40, 0.0.47 and 0.0.51 with real data.

Use what the repository has: `testkit/chaos_job.py`, `engine_chaos.py`, `chat_stress.py`, `app_stress.py`, `soak_app.py`, `all_tools.py`, `scroll_audit.js`, `overlap_audit.js`, `smooth_audit.js`, `template_audit.py`, `device_check.py`.

## 10. The gate

On the final commit, run by M2, not by the people who wrote the code:

1. `cd app && ruff check && python ../testkit/ui_lint.py && python ../testkit/flags_doc.py --check`
2. `python -m pytest -q -n auto -p no:cacheprovider tests`: no failures. Failures caused only by the computer are listed by name with the reason.
3. `testkit/run_all.sh /tmp/mp-qa python3`: every suite passes.
4. The whole ask bank, appendix B and appendix C.
5. All 60 decks, the secret 15 included, judged by five fresh judges.
6. Two hours of `soak_app.py` with chats, decks and previews: memory does not climb, no helper is left running. Start this at hour 9 on the newest build and repeat for 20 minutes on the final one.
7. P3's security review of the diff: new tools, frames, clipboard, microphone, sharing, archives (paths that climb out of the folder, zip bombs).
8. Settings and refusal rules are fewer than at the start.
9. The version stays 0.0.52 if that has not been released, else 0.0.53. Release notes in `packaging/release-notes.md` say only what is true.

If the gate fails, fix or revert until it passes. A smaller result that works beats a larger one that does not.

## 11. The report

`docs/plan/swarm/report.md`, two pages at most, plain words:

- what a user can do now that they could not do yesterday;
- each bug from section 6: fixed, not a bug, or open, with its test;
- before and after pictures of 12 slides, the 12 that changed most, and the judges' scores;
- what is still worse than Claude or ChatGPT, honestly;
- what needs the owner: signing, gateway work, connector accounts, decisions;
- agents run, tokens and live dollars spent.

Then push `swarm/integration` and open one draft pull request into `main` with the report as its text. Do not merge. Do not release.

## Appendix A: `testkit/heavy.sh`

```bash
#!/bin/bash
# heavy.sh CMD...: run CMD when one of HEAVY_SLOTS places is free, so many agents share one computer.
D=/tmp/mp-heavy; mkdir -p "$D"; N="${HEAVY_SLOTS:-4}"
while :; do
  for i in $(seq 1 "$N"); do
    if mkdir "$D/$i" 2>/dev/null; then
      echo $$ > "$D/$i/pid"; trap 'rm -rf "$D/$i"' EXIT; "$@"; exit $?
    fi
    p="$(cat "$D/$i/pid" 2>/dev/null)"
    [ -n "$p" ] && ! kill -0 "$p" 2>/dev/null && rm -rf "$D/$i"
  done
  sleep 2
done
```

## Appendix B: `testkit/ask_matrix.py`

Today: 30 of 31 fail.

```python
"""Everyday asks and the files a good model makes for them: what the end-of-turn tidy hides, and what gets no file card.
Run from the repository root: python3 testkit/ask_matrix.py   (exit 1 while any ask loses a file)"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from meshpool_harness.agent import tidy
from meshpool_harness.core import deliver
CASES = [
    ("Make me a zip of these three files", ["files.zip"]),
    ("Bundle the deck and the Excel model together so I can email them", ["deck.pptx", "model.xlsx", "bundle.zip"]),
    ("Compress the report and the spreadsheet for me", ["report.docx", "sheet.xlsx", "out.zip"]),
    ("Package everything for the client: deck, workbook and memo", ["deck.pptx", "wb.xlsx", "memo.docx", "client.zip"]),
    ("Make me a tar.gz of this folder", ["folder.tar.gz"]),
    ("Build me a simple calculator app", ["index.html", "app.js", "style.css"]),
    ("Make a snake game", ["index.html", "game.js", "style.css"]),
    ("Build a landing page for my bakery", ["index.html", "style.css", "script.js", "logo.svg"]),
    ("Build me a dashboard from this sales data", ["dashboard.html", "data.json", "chart.js"]),
    ("Write me a chrome extension that blocks ads", ["manifest.json", "background.js", "popup.html"]),
    ("Create a calendar invite for Monday 3pm", ["invite.ics"]),
    ("Make a contact card for me", ["contact.vcf"]),
    ("Turn this into a Jupyter notebook", ["analysis.ipynb"]),
    ("Write a script to rename my photos", ["rename.py"]),
    ("Automate renaming my invoices every month", ["rename_invoices.py"]),
    ("Make a Dockerfile and config for this service", ["Dockerfile", "config.yaml"]),
    ("Give me the chart from the deck as a separate file too, plus the deck", ["deck.pptx", "revenue.png"]),
    ("Make a deck and give me the speaker notes separately", ["deck.pptx", "speaker-notes.txt"]),
    ("Make a deck and also export it so I can read it on my phone", ["deck.pptx", "deck.pdf"]),
    ("Create a one pager and the data behind it", ["onepager.docx", "data.csv"]),
    ("Give me each slide of Board.pptx as a picture, all in one file", ["slide-1.png", "slide-2.png", "slides.zip"]),
    ("Translate the subtitles to Arabic", ["subs.srt"]),
    ("Make a 3D model of a phone stand", ["stand.stl"]),
    ("Draft an email to the client with the proposal", ["proposal.docx", "email.eml"]),
    ("Write a SQL query and save it", ["q.sql"]),
    ("Give me the API schema", ["schema.json"]),
    ("Create a React component for a pricing table", ["Pricing.tsx", "pricing.css"]),
    ("Keep a backup of the presentation, then update the deck", ["deck backup.pptx", "deck.pptx"]),
    ("Write a letter, before and after versions", ["letter before.docx", "letter after.docx"]),
    ("Build a slide deck template", ["template.potx"]),
    ("Create a LaTeX paper", ["paper.tex", "paper.pdf"]),
]
bad = 0
for ask, files in CASES:
    d = Path(tempfile.mkdtemp())
    before = tidy.snapshot(d)
    for f in files:
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_bytes(b"x" * 50)
    hidden = [os.path.relpath(p, d) for p in tidy.strays(d, before, [ask])]
    no_card = [f for f in files if Path(f).suffix.lower().lstrip(".") not in deliver.DELIVERABLE]
    if hidden or no_card:
        bad += 1
        print(f"FAIL {ask}\n     hidden: {hidden}\n     no card: {no_card}")
print(f"{bad} of {len(CASES)} asks lose a file")
sys.exit(1 if bad else 0)
```

## Appendix C: `testkit/ask_e2e.py`

The same through the real app, with a scripted model. Today: 4 of 4 fail. Add the ask bank to `ASKS`. If B2's folder card is built, change the check so that one card for the folder counts for every file in it.

```python
"""Drive the real app with a scripted model: what a person would get for an ask. No paid calls.
python3 testkit/ask_e2e.py PORT   (starts its own mock on PORT+1 and its own app on PORT)"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "testkit"))
PORT = int(sys.argv[1]); B = f"http://127.0.0.1:{PORT}"
W = Path(tempfile.mkdtemp(prefix="ask-e2e-")); CASES = W / "cases.json"; CASES.write_text("{}")
src = (R / "testkit" / "mock_llm.py").read_text()
a, b = src.index("def _asked_tools"), src.index("def plan(messages, tools)")
OVER = '''def _asked_tools(messages, names):
    cases = json.load(open(os.environ["ASK_CASES"]))
    at = calls = None
    for i, m in enumerate(messages):
        if m["role"] == "user":
            c = m.get("content")
            t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            for ask, cs in cases.items():
                if ask in t:
                    at, calls = i, cs
    if at is None or str(messages[0].get("content", "")).startswith("You are the INDEPENDENT"):
        return None
    done = [m for m in messages[at + 1:] if m["role"] == "tool"]
    if len(done) >= len(calls):
        return ("text", "Done.")
    name, args = calls[len(done)]
    if name == "shell" and _run(names, args["command"]):
        return _run(names, args["command"])
    full = next((n for n in names if n == name or n.endswith("__" + name)), None)
    return ("tool", full or f"mcp__meshpool-office__{name}", args)


'''
(W / "mock.py").write_text(src[:a] + OVER + src[b:])
home = W / "home"; (home / "user").mkdir(parents=True)
(home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{PORT + 1}/v1\nMESHPOOL_API_KEY=test-key-1234\n")
env = dict(os.environ, ASK_CASES=str(CASES), MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), HOME=str(home / "user"),
           MESHPOOL_PRINT_LAUNCH_URL="1", MH_BROWSER_HEADLESS="1", MH_LEARN="0", MH_ALLOW_SYSTEM_SOFFICE="1")
mock = subprocess.Popen([sys.executable, str(W / "mock.py"), str(PORT + 1), str(W / "mock.jsonl")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(PORT), "--no-browser"], cwd=str(R / "app"), env=env, stdout=open(W / "app.log", "w"), stderr=subprocess.STDOUT)
for _ in range(120):
    try:
        urllib.request.urlopen(B + "/", timeout=2); break
    except Exception:
        time.sleep(0.5)
from ui_token import token
TOK = token(B)


def call(p, body=None):
    r = urllib.request.Request(B + p, data=None if body is None else json.dumps(body).encode(), headers={"X-Meshpool-Token": TOK, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=300).read() or b"{}")


def run(ask, calls, limit=200):
    d = Path(tempfile.mkdtemp(prefix="case-", dir=W)); (d / "notes.txt").write_text("hi"); (d / "data.csv").write_text("a,b\n1,2\n")
    CASES.write_text(json.dumps({ask: calls}))
    call("/api/projects", {"action": "add", "path": str(d)})
    sid = call("/api/agent", {"workdir": str(d), "harness": "meshpool-work", "kind": "cowork", "mode": "bypass"})["id"]
    call(f"/api/agent/{sid}/send", {"text": ask}); time.sleep(1); end = time.time() + limit
    while time.time() < end:
        v = call(f"/api/agent/{sid}?since=0")
        if v["state"] in ("idle", "error"):
            break
        time.sleep(0.4)
    files = [p.relative_to(d) for p in d.rglob("*") if p.is_file() and p.name not in ("notes.txt", "data.csv")]
    cards = [f.get("path") or f.get("name") for e in v["events"] if e["type"] == "files" for f in e.get("files", [])]
    return {"state": v["state"], "visible": sorted(str(p) for p in files if ".meshpool" not in p.parts),
            "hidden": sorted(p.name for p in files if "work" in p.parts), "cards": sorted(cards)}


sh = lambda c: ["shell", {"command": c}]
ASKS = [
    ("Bundle the workbook and my notes together so I can email them", [sh("python3 -c \"import openpyxl;openpyxl.Workbook().save('model.xlsx')\""), sh("zip -q bundle.zip model.xlsx notes.txt")], {"model.xlsx", "bundle.zip"}),
    ("Build me a simple calculator app", [sh("echo '<script src=app.js></script>' > index.html; echo 'x=1' > app.js; echo 'b{}' > style.css")], {"index.html", "app.js", "style.css"}),
    ("Create a calendar invite for Monday 3pm", [sh("printf 'BEGIN:VCALENDAR\\nEND:VCALENDAR\\n' > invite.ics")], {"invite.ics"}),
    ("Write a python script that renames my photos", [sh("echo 'print(1)' > rename.py")], {"rename.py"}),
]
bad = 0
try:
    for ask, calls, want in ASKS:
        r = run(ask, calls); lost = sorted(want - set(r["visible"])); quiet = sorted(want - set(r["cards"]))
        bad += bool(lost or quiet or r["state"] != "idle")
        print(("FAIL " if lost or quiet else "ok   ") + ask, "| hidden:", lost, "| no card:", quiet, flush=True)
finally:
    app.terminate(); mock.terminate()
print(f"{bad} of {len(ASKS)} asks fail"); sys.exit(1 if bad else 0)
```
