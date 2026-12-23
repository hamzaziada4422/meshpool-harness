# Consumer journeys and how each is tested

Every journey a user can take in the meshpool app, and the test that walks it. `run_all.sh` runs the suites against
local apps and the mock model (no paid calls); how to run it is at the end of this page. "Hermes" in the table means the
packaged app's own copy: a source checkout has none, and the suites then say so and test the other agents.

| # | Journey | Harnesses | Test |
|---|---|---|---|
| 1 | First launch on a fresh install: the sign-in screen, a sign-in that is cancelled, a sign-in that works, the import step, first screen | all | `ui_crawl.js` (fresh app, `mock_signin.py` in the browser's place) |
| 2 | Every settings page: models, keys, about, harnesses, connectors, skills, MCP, permissions, usage | all | `ui_crawl.js`, `about.js`, `e2e_full.py` |
| 3 | Test the connection, list models, set a favourite and the default model | all | `e2e_full.py` |
| 4 | Add a project, rename it, browse its files | all | `e2e_full.py` |
| 5 | Preview files: image, Word, Excel, PowerPoint, text PDF, scanned PDF, CSV, Power BI | all | `e2e_full.py` |
| 6 | Edit and save a file; attach a file to a message | all | `e2e_full.py` |
| 7 | Git status panel, terminal panel (run and stop), CI panel | all | `e2e_full.py` |
| 8 | Pick a harness; see what each is best at; add and remove a custom harness; set the default for a mode | all | `e2e_full.py`, `modes.js` |
| 9 | Auto picks a harness for code, documents, data, research and lead-gen tasks | Auto | `e2e_full.py` |
| 10 | Start a chat, approve a tool call, get a reply | Code, Work, Hermes | `e2e_full.py` |
| 11 | Add to a running task; stop it (button, Esc) within 5 s | Code, Work, Hermes | `e2e_full.py`, `midrun.js` |
| 12 | Interrupt with a new message: the new message is answered, the old task is not continued | Code, Work, Hermes | `e2e_full.py`, `intr.js` |
| 13 | Approvals (a step that uses the internet): allow, always allow, deny with a note | all | `midrun.js` |
| 14 | Switch model, plan mode, switch mode or harness mid-run, reload the page mid-run, two runs at once, double send | all | `midrun.js`, `e2e_full.py` |
| 15 | Rename, pin, search, archive and delete threads; undo (checkpoints) | all | `e2e_full.py`, `midrun.js` |
| 16 | Read a PDF and a Power BI file through the agent | Code, Work | `e2e_full.py` |
| 17 | Write a script and run it | Code, Work, Hermes | `journeys.py` |
| 18 | Use an imported skill in chat (`$claude-skill`) | Code, Work, Hermes | `journeys.py` |
| 19 | Create, toggle and remove a skill; import skills and MCP servers from Claude Code, Codex, Cursor, Claude Desktop | n/a | `e2e_full.py` |
| 20 | MCP: toggle servers, built-in servers start, an MCP tool is called in chat | Code, Work, Hermes | `e2e_full.py`, `journeys.py` |
| 21 | Connectors: catalog, custom connector with a token, disable, remove, OAuth sign-in from start to end | n/a | `e2e_full.py`; the real services: `connectors_live.py` (needs the internet) |
| 22 | Instructions, memory, scheduled tasks (add, pause, run now, reply, delete, bad schedule refused) | n/a | `e2e_full.py` |
| 23 | Web search answers or explains what is missing | n/a | `e2e_full.py` |
| 24 | Make a Word document with Meshpool Work | Work | `journeys.py` |
| 25 | Browser use: open a page, see its elements, fill a read-only date field | Code | `journeys.py` |
| 26 | A thread naming an agent an older version had (`claude-code`) opens in Meshpool Code | n/a | `e2e_full.py` |
| 27 | Command line: `meshpool check`, `meshpool run` | CLI | `journeys.py` |
| 28 | Code tools when turned on (`MH_OBSERVE=1` with `MH_ENGINE_STYLE=meshpool`; the default code style does not offer them): probe | Code | `journeys.py` (second app) |
| 29 | Click every control in every state (home, finished thread, mid-run, waiting for approval), two levels deep | all | `crawl_all.js` |
| 34 | Memory saved in one agent reaches every agent; every agent can schedule a task | all | `memory_check.py` |
| 33 | Stop stops within 5 s for every harness, during a slow model reply, a long command or a slow tool; nothing from the stopped request appears later | Code, Work, Hermes | `stop_check.py` |
| 30 | Nothing jumps or flickers: layout stays still while a task runs and settles in one step on every click; scroll, menus and typing survive live updates | all | `jitter.js` |
| 31 | Update from inside the app: the update bar appears, Update now installs, restarts and comes back on the new version | n/a | `update_flow.sh` |
| 53 | Every page and Settings tab at four window sizes, the sidebar and a very long chat: nothing scrolls sideways, every scroller reaches its end, no page stays on Loading, no errors | all | `scroll_audit.js` (Chromium, and WebKit for the Mac app's window) |
| 54 | Smoothness on heavy data with the processor slowed 4 times: opening chats, pages, menus and Settings, typing, scrolling, sending. First response, longest block, lost frames, layout shift, text that jumps while scrolling | n/a | `smooth_audit.js` |
| 55 | Every screen, menu, dialog and card at two window sizes in light (run alone it does four sizes, light and dark): nothing overlaps or is covered, no name is cut without "...", every control is at least 24 px, rows line up | all | `overlap_audit.js` (with `seed_overlap.py`; `SELFTEST=1` checks the audit itself) |
| 32 | Real tasks on the real model (paid, about $1): code fixes, a web page, Word, Excel, PowerPoint, PDF, editing a contract, invoices to Excel, letters | Code, Work, Hermes, Auto | `practical/practical.py` |
| 35 | Upgrade from 0.0.9: old memory becomes facts, the old files are backed up, nothing is lost | all | `journeys_010.js` (upgrade app), `app/tests/test_memory_v3.py` |
| 36 | Memory page: browse, search, edit inline, pin, change scope, archive with Undo, restore from history | n/a | `journeys_010.js`, `shots_memory.js`, `app/tests/test_memory_api.py` |
| 37 | A noticed fact waits in "Meshpool thinks"; Yes makes it active, No archives it and it is not suggested again | all | `journeys_010.js`, `test_memory_v3.py` |
| 38 | A reply shows how many memories it was given, with Edit and Wrong on each | Code, Work | `shots_chat.js`, `journeys_010.js` |
| 39 | "What the agent will see" matches the context the agent received; a fact can be left out of one chat | all | `journeys_010.js`, `shots_chat.js` |
| 40 | Incognito chat reads and writes no memory, learns nothing, logs nothing for suggestions or summaries | all | `journeys_010.js`, `test_memory_v3.py` |
| 41 | First run: starters from the user's own file names, or sample files in an empty folder | n/a | `journeys_010.js`, `app/tests/test_firstrun_away.py`, `shots_home.js` |
| 42 | Accept a schedule suggestion: the form opens prefilled, "Only tell me when something changed" is on | n/a | `journeys_010.js`, `app/tests/test_insights.py` |
| 43 | Dismiss and mute a suggestion; a dismissed one never returns; at most two on the home screen, one per type | n/a | `journeys_010.js`, `test_insights.py` |
| 44 | Next-step chips under a reply; they go on the next message | n/a | `test_insights.py` |
| 45 | While you were away: finished runs, and only real changes for tasks set to tell you on change | n/a | `journeys_010.js`, `test_firstrun_away.py` |
| 46 | Your work page and the recap image (counts only, no chat text) | n/a | `journeys_010.js`, `shots_home.js`, `app/tests/test_yourwork.py` |
| 47 | Edit a deck Meshpool made: a "make these your defaults" suggestion, accepting writes learned facts | n/a | `app/tests/test_teach.py` |
| 48 | Suggestions off hides everything | n/a | `journeys_010.js`, `test_insights.py` |
| 49 | Code sessions grouped by folder: collapse, search, new session in a folder, group by date | Code | `shots_code.js` |
| 50 | Turn latency is not slower than 0.0.9 | all | `latency.py` |
| 52 | Browser use from a cold start: Playwright installs itself, an existing Chromium is used, a page opens | Code, Work | `app/tests/test_browser_out_of_the_box.py` |
| 51 | Import from other agents: preview, dry run, ticked items only, secrets left behind, logins never read, memories wait in the tray | n/a | `shots_import.js` (with `seed_agents.py`), `app/tests/test_agent_import.py` |

Not testable in this Linux container, so checked by other means:

- **Computer use:** it controls macOS and Windows desktops only. `journeys.py` checks that it fails with a clear
  message here. A real check needs a Mac or Windows machine.
- **ChatGPT sign-in:** it needs a real ChatGPT account. `app/tests/test_chatgpt_wire.py` checks it against a mock.
- **Installers (dmg, exe):** `packaging/mac/test.sh` on a Mac, NSIS on Windows.

## Run it (no paid calls)

```sh
bash testkit/run_all.sh QA_DIR PYTHON
```

`QA_DIR` is any folder outside the checkout. `PYTHON` is a Python that has `app/requirements.txt`, `python-docx`,
`python-pptx`, `openpyxl`, `reportlab` and `Pillow`. Node needs `playwright` with its Chromium.

It prints one line per suite with the passed and failed counts, and exits 1 when a suite failed, crashed, ran out of
time or did not run. A suite that did not run counts as failed. Results are in `QA_DIR/run-HHMMSS/`.

What it does for you:

- **Test files.** `make_fixtures.py QA_DIR` makes `fakehome/` (one skill or MCP server for each app the importer reads)
  and `proj-src/` (Word, Excel, PowerPoint, PDF, scan, picture, CSV and Power BI files). The files are the same every time
  and need no network. It keeps a `QA_DIR` that already has them.
- **No real model.** `no_paid_calls.sh` takes every credential variable (`OPENAI_*`, `CODEX_*`, any other provider's,
  cloud and GitHub tokens) out of the environment, and sends every address except this computer to a proxy that is not
  there. A made-up key is not enough: some proxies add a real key to calls by themselves. The run also fails when an app's
  call log (`usage/calls-*.jsonl`) names a host other than this computer, and prints the host, the calls and their cost.
- **Stand-ins.** The mock model (8911, and 8912 for the heavy app), an MCP server (8977) and a sign-in service (8794).
- **Apps.** 8799 (main), 8798 (fresh install), 8797 (`MH_OBSERVE`), 8796 (heavy use: 250 chats, a very long chat and
  memory), 8791 and 8792 (update). It uses `/tmp/proj1` and `/tmp/proj2` as project folders.
- **Cleaning up.** It stops the programs it started, and apps an earlier run of this checkout left on those ports. It
  checks each program's folder first and never touches another one. If a port is taken by something else, it stops and says so.

Useful while you work on the kit:

- `ONLY="journeys intr"` runs those suites. The others count as failed. `journeys` needs `e2e_full` first, which imports
  the skills and servers it uses.
- `KEEP=1` leaves the apps running.
- `SUITE_TIMEOUT` is the seconds one suite may take (default 5400).

**WebKit.** The Mac app's window is WebKit, so `scroll_audit.js` runs in it too (`ENGINE=webkit`). It uses Playwright's
WebKit when that is installed (`npx playwright install webkit`). Otherwise it uses WebKitGTK through `webkit_gtk.js`
(Debian and Ubuntu: `apt install webkit2gtk-driver xvfb`). With neither, the suite fails. WebKitGTK is close to the Mac's
engine but not the same, so check a layout fix on a Mac as well.
