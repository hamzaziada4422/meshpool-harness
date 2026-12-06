# Polish audit

What a new user meets from first launch to a first real result, measured on the source build of 6 Dec 2026
(branch polish/ux-solid, from main at 7ff85e56). Each row has a severity, the time or clicks it costs and a
screenshot. Rows marked fixed name the commit; the rest are the work of the later phases.

Severity: high means a new user can stall, lose work or lose trust; medium means it slows them or confuses them;
low means it looks unfinished.

## How this was measured

- The app ran from source with an empty data folder, against the mock model (testkit/mock_llm.py) and, for the
  first-result journeys, against llm.meshpool.ai on deepseek-v4.1-flash. That run cost under $0.30 in all.
- Screens: `node testkit/polish_shots.js OUT PORT_NOKEY PORT_KEY PORT_OFFLINE`, light and dark, 1440x900 and 1280x720
  (56 screenshots, a curated set in polish/before).
- Motion: `node testkit/motion_audit.js OUT PORT`, then `python3 testkit/motion_strips.py OUT`. It records layout
  shift, long tasks, frame gaps, DOM churn and scroll jumps per interaction, and cuts a 10 frames a second strip from
  the video. polish/before/motion and polish/after/motion hold the strips and motion.json.
- Real first results: `node testkit/real_first_result.js OUT PORT` (sample starter, a deck, a spreadsheet), with a
  screenshot every 10 s.
- Quit and reopen mid-task: the server was killed during a streaming reply, restarted, and the page reloaded.

Headless Chromium renders in software, so frame gaps are pessimistic. Layout shift, churn and scroll jumps do not
depend on the GPU.

## Time to a first result

| Journey | Before | Notes |
|---|---|---|
| First launch to the key field | 1.6 s, 0 clicks | One screen. Wrong key gets an inline error. |
| Key accepted to home | 2 screens, 2 clicks | The folder step came second ("Choose where meshpool can work"). Now 1 screen, 1 click (d34abdfa). |
| First chat reply (mock) | 0.6 s | Fast. The footer kept saying Writing for 2 s after the reply (fixed, 95552f15). |
| Sample starter on a real model | 26 s, 8 approvals | Q3_sales_summary.pptx, under $0.01. Ends with "Checked · 2 to look at". |
| 5-slide deck on a real model | 4 min 36 s, 0 approvals | The progress card is good; its bar reaches about 90% at 45 s and then waits 4 minutes. |
| Bakery budget spreadsheet on a real model | 1 min 27 s, 8 approvals, $0.05 | Opens clean, "Checked · fixed 3 things". Leaves inspect_xlsx.py in the folder. |

The under 3 minutes goal holds for the starter and the spreadsheet only if the user clicks Allow eight times. It does
not hold for the deck.

## Friction points

| # | Where | What happens | Cost | Severity | Screenshot | Status |
|---|---|---|---|---|---|---|
| F1 | First task in Work | Work defaults to "Asks before changes". The sample starter asked 8 times: look at files, run a Python step (5 times), run a LibreOffice step, and delete its own preview files. The spreadsheet asked "Run a Python step?" 8 times. | 8 clicks, about 20 s of reading each time | high | real-starter-020s.jpg, 10b-approval-card | Phase 2. Decision D3. |
| F2 | Approval card | Title is jargon ("Run a Python step on hello.py (2 steps: python3, python)?"). The note field placeholder is cut off ("Note for the agent (opt"). | Reading time | medium | 10b-approval-card | Fixed 043dbb47: the card asks the plain line ("Read hello.py and run a calculation?"), the command is under Details, and the note reads "Add a note (optional)" |
| F3 | Onboarding | Two steps: key, then "Choose where meshpool can work" with three options, one of them the whole home folder. Code refused to start without a folder. | 1 extra screen, 1 decision a new user cannot judge | high | 01-first-launch | Fixed d34abdfa: one step; Code works in the meshpool folder until another is picked. |
| F4 | Onboarding | Own OpenAI-compatible key was hidden unless MESHPOOL_SIGNINS was set. | A user without a meshpool key had no way in | high | 01-first-launch | Fixed d34abdfa |
| F5 | Home | Starters name files the user does not have ("Make a pitch deck from these files", "Build a DCF from this annual report"). Only "Try it with sample files" works on a first launch. | A dead end on the first click | high | 03-home-work | Fixed f3461bd4: three starters, each on a bundled sample; no skill suggestions on a starter's text |
| F6 | Home | The composer has three unlabelled icons (+, eye, lock) and three chips under it (Project, Recommended, Asks before changes). | Visual noise, guesswork | medium | 03-home-work | Fixed 4af12f7b: + and send in the box, one model chip under it ([p3-home-work](polish/after/p3-home-work-light.jpg)) |
| F7 | Model chip | The chip says "Recommended", the menu says "Auto (recommended)". DeepSeek V4.1 Flash is listed twice. No prices. | Confusion | medium | 04-model-picker | Fixed 4af12f7b: both say Recommended; one row per model, a heading per maker, price per 1M and a hint ([p3-all-models](polish/after/p3-all-models-light.jpg)) |
| F8 | Settings | 17 sections (Account, Billing, Usage, Appearance, Your meshpool, Capabilities, Notifications, Permissions, Privacy, Plugin settings, Scheduled tasks, Slide library, Company and brand, About and updates, Advanced, Models and providers, Code). Models shows "DeepSeek V4.1 Flash · DeepSeek 1" and "· DeepSeek 2". | Hunting | medium | 11-settings, 12-settings-models | Fixed 87ed6145: five sections, Advanced and About, with search ([p3-settings](polish/after/p3-settings-light.jpg)) |
| F9 | Model error mid-reply | Before: the partial reply was erased and typed again on each of up to 5 attempts, with a grey "Trying again" line per attempt, over more than 30 s, and the page jumped on each attempt. | 30 s of flicker | high | motion/16-model-error-mid-reply | Fixed cd6975b5 and 95552f15: one line, the reply stays, no jump between attempts |
| F10 | Model error, final | Ends in a red paragraph of 3 lines with "HTTP 502 bad gateway from 127.0.0.1:8911, model deepseek-v4.1-flash; the service said: upstream failed". | Jargon at the worst moment | high | 10-model-error | Fixed 38328a77: one sentence and Try again; where it happened, the service's words and the request id are under Details |
| F11 | No internet | "The AI service is not answering. Trying again in 50 s." It never says to check the connection. The footer says "Waiting for the model service 2 min". | The user cannot tell whose fault it is | medium | 10c-no-internet | Fixed 38328a77: "Check your internet connection. Trying again in 30 s."; the footer says Reconnecting |
| F12 | Quit mid-task, reopen | The chat comes back with "meshpool closed while this was running, so it stopped. Everything done so far is kept" and Continue. The partly written reply is gone, so "everything is kept" is not true for the text. | Lost text, a claim that is not true | high | quit-4-reopened | Fixed 38328a77: the reply so far is saved while it streams and comes back, marked as cut off, above Continue |
| F13 | App server gone while open | Red line "meshpool isn't responding. If this keeps happening, quit and reopen meshpool. Retrying… Reload". The footer keeps counting "Writing 7 s". | Mixed signals | medium | quit-2-server-gone | Fixed 38328a77: one line ("meshpool lost touch with this chat. Reconnecting."), and the footer stops counting |
| F14 | Deck progress | The bar is at about 90% at 45 s, then "Checking every slide" runs for 4 minutes. | Feels stuck | medium | real-deck-060s | Fixed 38328a77: each stage has its own share of the bar and creeps toward it, so the checking stage keeps moving |
| F15 | First result checks | The starter ended with an amber "Checked · 2 to look at" on a one-slide summary. The spreadsheet leaves inspect_xlsx.py beside the workbook and lists it as changed. | Doubt about the result, clutter | medium | real-starter-020s, real-sheet-end | Open: needs the model to keep helper scripts in $TMPDIR (it is told to) or a rule for hiding them. Decision D9 |
| F16 | Footer | "Enter adds to the task · Esc stops · This ch..." is cut off at both sizes. | Looks broken | low | 10b-approval-card | Fixed 043dbb47: while a task runs only the keys show; the cost comes back after |
| F17 | Sidebar | Same-title chats get "(2)", "(3)", "(4)". Nine entries before the first chat (New, Search, Projects, Artifacts, Scheduled, Memory, Recap, Plugins, Add a folder). | Noise | low | 10b-approval-card | Sidebar part fixed 87ed6145: New, Search, Projects, Artifacts, More. Same-title numbering kept: it is the earlier fix for rows that looked identical (CXO U-H4), and a name the user gives is never numbered |
| F18 | Brand casing | "Meshpool Work" (2), "Meshpool Code" (1) in UI strings, and many "Meshpool" strings in desktop.py (17), agent_api.py (16), files_api.py (8). | Inconsistent | low | | Fixed: the page lowercases older names on display, and 3dee8565 lowercases the text the model reads and repeats. The desktop.py, agent_api.py and files_api.py hits are comments, file names and IDs (Meshpool.ico, Meshpool.Desktop). App bundle and installer names: decision D8 |
| F19 | Streaming markdown | Headings, bold and lists already render as they arrive. Half table rows, an open `*italic` and a lone `|` showed raw for a moment. | Flicker of raw syntax | medium | 08-markdown-streaming | Fixed cd6975b5 |
| F20 | Download size | Meshpool.dmg 705 MB, Intel 754 MB, Setup.exe 818 MB, Linux 1,120 MB. LibreOffice, Chromium, Python, Node and a 51 MB slide library are bundled. | Long first download | medium | | Phase 2. Decision D4. |

## Motion

The numbers were good before any change, so the problems were in what moves, not in dropped frames. Cumulative layout
shift stays under 0.007 in every interaction, menus open in under 70 ms with no long task, and settings opens with one
50 ms frame. The frame strips showed what the numbers missed.

| Interaction | Before | After |
|---|---|---|
| Send the first message | Blank chat for 0.4 s between the home view and the message; one 150 ms long task; Writing stayed 2 s after the reply | Message on screen at +0.0 s; no long task; Writing ends with the reply |
| Stream a markdown reply | Raw table pipes and asterisks for a frame; 29 scroll events | Rendered as it arrives; 27 scroll events, no jump back |
| Model error mid-reply | Reply erased and retyped per attempt, a line per attempt, page jumped each time; 33 text redraws, 28 scroll events | Reply stays dimmed, one line, 11 redraws, 15 scroll events, no jump back (Phase 4 rerun) |
| Allow an approved step | A 114 px scroll jump back after the card closes | No jump back (ead29fad): while a turn runs the column keeps its height until the reply fills it |
| Type in the composer on home | The starters and the title shift by a few pixels as the box grows (CLS 0.0063) | CLS 0 in the after run, with no change aimed at it; to confirm in the Phase 4 rerun |

Both motion problems left after Phase 3 are gone in the Phase 4 rerun (scroll_jumps_back is empty in every interaction).

## Size and cold start

| | Measured |
|---|---|
| Installers, 0.0.28 | Mac 705 MB (Intel 754 MB), Windows 818 MB, Linux 1,120 MB |
| Largest parts | LibreOffice (pruned), Chromium, Python, Node, the 51 MB slide library |
| Cold start from source, Linux container | Server answers in 0.30 to 0.38 s; the composer is visible 0.12 s later (3 runs, empty data folder) |
| Cold start of the packaged apps | Not measured here. The Phase 6 release gate starts each packaged app on its platform but does not time it yet |

Lazy download of the optional parts is decision D4.

## After each phase

| Phase | Journeys rerun | Result |
|---|---|---|
| 0 | All of the above | This page |
| 1 | README, release page, in-app copy | No "best" or unsupported claims left; Codex's lead stated in both. In-app copy had none; casing is lowercased on display. |
| 2 | First launch, home, Code home, quit and reopen | Key to home in 1 screen; own key offered; Code starts in the meshpool folder; three sample starters ([home-first-launch](polish/after/home-first-launch.jpg)). Open: first-task approvals (D3), packaged cold start (Phase 6). |
| 3 | Home, + menu, model picker, Settings, sidebar, Code home | Work's composer is +, send and one model chip; access is in the model menu (its chip shows only off the default, and always in Code); Settings has 6 entries; the sidebar has 5. Every moved control is one click from where it was. [p3-plus-menu](polish/after/p3-plus-menu-light.jpg), [p3-sidebar-more](polish/after/p3-sidebar-more-light.jpg). MH_ settings listed in [docs/dev/FLAGS.md](../dev/FLAGS.md). |
| 4 | Motion audit, model error, no internet, quit and reopen, approval, deck progress, empty pages, keyboard, axe-core | No scroll jump back in any interaction; errors are one sentence and one action; an axe-core WCAG 2.1 AA run on home, a chat, the model and + menus, Settings and Code home is clean in both themes (48537881); every page has an empty state that says what goes there and how to start; Recap lines up with the other pages; one token file (brand/tokens.css); no gradients, glows or emoji labels (the gradients left are scroll fades). Open: F15 (D9). |
| 5 | Motion audit, every page, Settings, a chat, Code home | The versioned files have plain names (chat.js, home.js, settings.js, account_api.py), and `esc` is the one escaping helper. `testkit/ui_lint.py` runs in CI: every script parses, no global is defined twice, no console.log, and each file stays in its size budget. Motion audit unchanged: no scroll jump back. app.js is still one file; the staged ES-module split is D10. |
| 6 | Motion audit, About > Copy diagnostics, a mock chat and Quit | 432 silent excepts now log one redacted line with MH_DEBUG=1, and ruff S110 covers the whole app. Copy diagnostics shows a local report before copying it, with keys and the home folder hidden and no chat content ([p6-copy-diagnostics](polish/after/p6-copy-diagnostics.jpg)). Quit after a mock chat ends the app with exit code 0 in 1 s. The release gate needs all five platforms; it has not run yet (D11). pr-fast runs lint and the tests on every pull request push. Motion audit: no scroll jump back in any interaction. |
| 7 | Clone to running app with CONTRIBUTING, the installer text | `cache/` is out of the repository and ignored. The think-cell boundary is in the README, THIRD_PARTY_NOTICES and the Windows installer's welcome page, and the installed app now carries LICENSE. CONTRIBUTING starts with a quick start and the checks a pull request runs. |
