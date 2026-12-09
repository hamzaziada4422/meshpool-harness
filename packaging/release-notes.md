One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Pi, Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.30**
- **Replies are not cut off.** The reply limit is raised (32,000 tokens for Claude, 16,384 for others), a reply that still ends cut off says so, an empty reply in the middle of tool work is asked again, and after a lost connection the chat carries on instead of starting over.
- **A file you asked for is a file you get.** A file named as made but missing on disk sends the model back, and the reply says plainly when it could not confirm it. Cards always show, with Save to Downloads and Show in folder. An empty Word or PDF is refused instead of written blank.
- **Steadier app.** The window opens once and whole, the app no longer quits after a laptop sleep, orphaned LibreOffice processes are cleaned up while it runs, very long chats use far less memory, and there is a low-memory mode for 4 GB and 8 GB laptops.
- **Search works with no key.** Research reads rounds of sources until each question is answered, reads long PDFs and scanned pages, falls back to archived copies of blocked pages, weighs each number from two or three sources, and shows what it searched in a collapsible trail. Macro data for any country comes from the World Bank and IMF.
- **DCFs always produce a workbook.** Gaps are listed in one message and flagged on a Checks tab instead of refusing the build. A sheet-by-sheet spec and a staged playbook drive the model, with stale-data, beta, cost of debt and exit multiple checks, and no input labelled "given by the user" unless you gave it.
- **Excel has no error cells.** Every delivered workbook is scanned and recalculated, and every error value is fixed or named.
- **Decks keep the 0.0.29 look and gain a library.** A bundled shapes-and-diagrams library (148 slides, 159 components) is picked from and recoloured to the deck palette; your template cover and closing are kept; text contrast, overlap, empty pages and repeated graphics are checked before delivery; pictures and logos are allowed. A faster one-call deck path and a code-deck mode are included but off by default.
- **Office kits.** The agent has tools to read, fill and place content in your own PowerPoint templates and to build, check and audit Excel models, with the deck workflow steps (sentence case, no invented numbers, pre-render checks, a run log) served to the agent when it starts a deck.
- **Chat for non-technical users.** Internal reviews and scores are hidden unless developer mode is on, only the meshpool agent is offered (OpenCode, Codex, Hermes and Pi appear in developer mode), the model pill shows the model name, and dropping a file or typing a company name on Home starts the right build.
- **Safer by default.** A spend cap of $5 per task (type 0 for none), personal data scrubbed from requests, offline pricing for the spend estimate, and an uninstaller.
- **Market-data connectors** for Capital IQ, FactSet, Daloopa, PitchBook and Bloomberg Terminal are included. They need your own vendor licence and are untested without one.

**New in 0.0.28**
- **Change your API key in one step.** In Settings, Models and providers, press Change, paste your meshpool key and press Save: the key is checked and saved together, with no test button, model list or key scheme to fill in. In a terminal, run `meshpool login` (or type `/login` in a session) and paste the key. A model, key header or scheme left by another model service no longer makes the right key look refused, and it is cleared when you switch back to meshpool.
- **Save works for other model services again.** Saving a custom endpoint failed with "The key scheme must be bearer, basic, token or raw" after a test that had connected. Fixed.
- **OpenRouter removed** from the providers meshpool offers.
- **Clearer errors.** A refused key says where to change it: Settings, Models and providers, or `meshpool login` in a terminal.
- **Chart labels.** A chart's target or hurdle label no longer prints over a bar's value.

**New in 0.0.27**
- **Decks held to a reference standard.** Every deck goes through a hard quality gate before you get it. Each figure has to trace to a fact you gave or a cited source, a figure that disagrees with its chart is sent back, and nothing the writer put on a slide disappears without a note. The rules also catch:
  - a chart that adds nothing, such as two near-equal bars, a line that never changes or the same chart twice in a deck;
  - a date shown as a big number;
  - a range written in two units ("$1,106M to $1.3B");
  - a sensitivity grid turned into a bar chart;
  - a slide that is only a chart, with no argument beside it;
  - a figure stated three or more times on one slide.
  The story and the visual for each slide are planned first, then the one deck is improved in place: a rewrite that leaves a slide worse is undone and the writer told why, so a fix never makes the deck worse. The deck view shows which slides are ready.
- **Held to your own reference decks.** Add the decks your work must look like (the deck view's quality bar). They stay on your computer, and the reviewers then hold every slide to the nearest pages from them and send back what falls short. Every exhibit comes with its argument beside it, and a figure is stated at most twice on a slide.
- **Built on your master, in your colours.** Give meshpool one of your decks and it learns the master, the theme and the colours your slides actually use. It maps them to the deck's colour roles and checks contrast so text stays readable. A designed company master is followed exactly, layout by layout. Every shape the deck engine draws takes its colour from the theme, so a deck matches whatever template it is built on.
- **Deck chrome.** Cover variants, numbered section dividers, an agenda with page ranges, header logos, confidential and draft marks, and tracker tabs. Arabic decks are supported.
- **Charts that explain themselves.** Charts annotate themselves (CAGR arrows, callouts, reference lines). New kinds: diverging bars, histograms, dot plots and box summaries. The visual for each slide is chosen from the data and the deck's rhythm, with other ways to show it offered in the deck viewer.
- **Research that keeps the right company.** News and filings about a different company with a similar name are dropped. A private company's listed namesake is caught by its ticker or its dividend news.
- **Scanned statements to a DCF, Arabic included.** Scanned and photographed financial statements, in Arabic or English, are read and spread onto standard lines, with every total checked and doubtful cells cut rather than guessed. The DCF built from them now has a market check: it compares the result with the market price and consensus, runs a reverse DCF and checks each assumption.
- **Windows out of the box, including older laptops.** The whole test suite runs on Windows. The app finds a company proxy, ties its helper processes to the app so they end with it, and gives plain messages when a policy blocks something. It starts lighter and keeps background work and OCR threads bounded on older business laptops.
- **Plainer and safer.** Short, plain replies. A revision updates the same file. Questions come one at a time. A no-internet switch covers commands too, and check files are signed so a check cannot be faked. The web UI is hardened against script injection.

**What it does for you**
- **Code.** It reads your project, makes the change, runs the tests and shows every edit as a diff you can undo.
- **Office work.** Real, editable Word, Excel (with live formulas), PowerPoint and PDF files. Decks are built with native charts and diagrams, can use your own slide library, and are checked for layout, contrast and numbers before you get them. Anything it could not check is shown as not checked.
- **Research and data.** Web research with sources, and answers and charts from your own files.
- **Any model.** The meshpool endpoint, or your own OpenAI-compatible key. The model chip names the model you are on, and Usage shows what you saved against provider list prices.
- **On your computer.** Your files stay with you, it asks before anything risky, and LibreOffice, a browser, Python and Node come inside the app. meshpool is open source under the Apache 2.0 license.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([get one at meshpool.ai](https://meshpool.ai)) or your own OpenAI-compatible key. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
