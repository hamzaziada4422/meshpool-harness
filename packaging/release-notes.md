One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Pi, Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.29**
- **Switching models mid-task keeps your whole message.** A late error from the model you switched away from no longer sets the new model's limits, so your message is not cut and a fresh chat on the new model gets its full context window. A rate-limit wait ends as soon as you pick another model, and the next request goes to that model. When a message really is too long for a model, meshpool says your text was cut.
- **A correction stops the next action.** When you add a message while the agent works ("inspect only", "don't touch that file"), an action that changes something and has not started yet waits until the model has read your message, in every mode including Full Access.
- **Safer recovery after a crash.** A completed write is saved the moment it finishes, so a reopened chat does not do it again. A step that was running when the app closed is reported as "may or may not have finished", not "not run". A file someone edited after the agent last read it is not overwritten: the agent has to read it again first.
- **Long sessions keep your corrections.** When older steps are summarized, what you said after the task is kept word for word.
- **Figures are checked against the workbook.** A memo, deck or PDF written from a workbook is compared with it, and a figure the workbook does not have is named under the reply instead of "all good". A check that finishes late updates the line under the reply. The workbook is also checked against the files it was built from: an invoice counted twice or an amount on the wrong id is named, and so is a PDF older than the document it was exported from and a chart series with no values.
- **Stop means stop.** After Stop, no more model calls go out for that reply, and its check line says it checked only part of the work.
- **Every request is counted.** Health checks and requests that failed or were stopped now appear in usage, marked "cost not known" when the provider did not say.
- **Background work uses your model.** Chat summaries, what meshpool learns from a chat and compaction run on the model the chat uses (or your fast model), never on a built-in default you did not choose.
- **Changing providers is clean.** A new address in Settings never keeps the old one's protocol, a chat's model from the old provider gives way to the new default and says so, and Save sends one test message so it never says the model works before it has answered.
- **A silent provider ends the step.** When a provider sends nothing back for five minutes over all retries, the step ends with what happened (`MH_AGENT_SILENT_S`). A reply cut off mid-way is sent again.
- **Clearer lists.** Chats with the same title get numbers that stay put and never match another chat's name, and two models with the same name can be told apart in Settings.
- **Works on a narrow window and with a screen reader.** At phone width the top bar and the reply's Undo stay on screen, and a screen reader hears when a reply finishes, a warning, and what Undo did, instead of the ticking timer.
- **It checks its work before it says done.** A code task that changed source files does not end with "done" until the project's tests, build or lint have run after the last edit. If the last check failed, the agent has to fix it or say plainly that it still fails. Turn it off with `MH_VERIFY_FINISH=0`.
- **It changes course when a fix does not work.** When the same check fails the same way after an edit, the agent is told that change did not fix it and to test a different cause. On the third time it stops to write down what it tried and picks a different approach. Turn it off with `MH_STUCK_NOTE=0`.
- **Red CI builds, closed out.** After each failed push the agent is told whether CI failed the same way (the fix did not work) or differently (the earlier failure looks fixed). After three failed pushes in a row it stops pushing and reports what fails and why. CI failures come with the failing step and the right part of its log, and a request about a red build starts from the latest run. `MH_CI_ROUNDS` sets the limit; 0 turns it off.
- **CI's checks run here before a push.** meshpool reads the project's GitHub workflow files and, before the first push after an edit, asks the agent to run the same tests, lint and build steps locally, so a red build is caught in seconds instead of after a 30 minute wait. meshpool never runs those commands itself. Turn it off with `MH_CI_PREFLIGHT=0`.
- **It remembers what it already tried.** When you come back with "still broken", the agent is told which checks are still failing and which changes it already made for them, so it does not repeat them. The record survives long sessions being summarised. Turn it off with `MH_ATTEMPT_LOG=0`.
- **A fresh look on the third try.** When the same failure comes back a third time, a read-only sub-agent on your own model, which has not seen the earlier attempts, looks for the root cause and reports it. It cannot edit files or reach the internet. Turn it off with `MH_FRESH_DIAG=0`.
- **Flaky tests are caught.** The first time a check fails, only the failed tests are run again once. If they pass unchanged, the agent is told it is a flaky test and does not edit working code to "fix" it. A CI failure in tests that pass locally says it may depend on CI's environment. Turn it off with `MH_FLAKE_CHECK=0`.
- **A missing package is not a bug.** When a check fails because a package the project declares is not installed, a program is missing or the Python version is wrong, the agent is told to install the project's dependencies instead of editing code that works. Turn it off with `MH_ENV_FAIL=0`.
- **Was it already broken?** When a check fails the same way twice after an edit, meshpool runs it on the commit before your changes, in a temporary copy that is removed afterwards, and tells the agent whether its change caused the failure or it was already there. Turn it off with `MH_BASE_CHECK=0`.
- **Hung commands are named.** A command that prints nothing for two minutes while using a full CPU core is reported as hung, and one that uses no CPU as waiting on something, with the process id and how to find out where it is stuck. Turn it off with `MH_HANG_NOTE=0`.
- **Bugs are reproduced first.** For a bug report, the agent writes a test that fails because of the bug, fixes it, and shows the same test passing. A fix without that gets one reminder. Turn it off with `MH_REPRO_FIRST=0`.
- **Long commands keep running.** A slow build or a full test suite no longer blocks the reply or gets killed at the time limit: it keeps running and the agent checks back on it, and can type into a command that waits for input. Turn it off with `MH_EXEC_SESSIONS=0`.
- **Fewer extra rounds at the end of a reply.** Reminders at the end of a reply are capped at three per reply (`MH_NUDGE_BUDGET`), so simple requests finish sooner. Checks that the work passed are never skipped.
- **A question stays a question.** Asking it to look at, explain or report on something no longer turns into edits.
- **The Mac app stays open with several chats.** Two or more chats at once no longer make the Mac app quit, and a deck that fails its checks goes back to the model to fix.
- **One LibreOffice for everything.** Documents, decks and spreadsheets share one LibreOffice in the background instead of starting a new one for each job, so the computer stays fast.
- **For company rollouts.** IT can set a policy file for every computer (`/Library/Application Support/meshpool/policy.json`, `%ProgramData%\meshpool\policy.json` or `/etc/meshpool/policy.json`): the model service, allowed models, the most access a chat can have, connectors, web access, updates and support. Settings an organization sets show "Set by your organization". A broken policy file starts the app in its safest setup. See [docs/setup/it-deployment.md](docs/setup/it-deployment.md), including the silent Windows install.
- **A simpler app for desk teams.** With the teams profile (`MH_PROFILE=teams` or the policy file) there is no Code mode and no agent picker, the model menu offers Fast and Best, developer agents and skills are off, and permissions use plain words.
- **Start with a sample.** After setup, the first screen offers "Try it on a sample" and "Use my own files" above the usual starters.
- **Private support reports.** When a company sets a support address, Report this sends the report there instead of GitHub. You see everything it sends, with keys removed, and confirm first.
- **Opt-in crash reports.** Off by default. When turned on, they carry the version, the system, feature names and error codes, never your prompts, files or replies.
- **Where your data goes.** A new page, [docs/DATA.md](docs/DATA.md), says what stays on your computer and what goes to the model. Settings links to it and to the privacy and terms pages.
- **Arabic, first draft.** Set `MH_UI_LANG=ar` for Arabic setup, composer and settings headings, with the sidebar on the right. The translation is a draft for review.
- **Ready for meshpool sign-in.** "Sign in with meshpool" in the app and `meshpool login --device` in a terminal are built and stay off until the service is ready (`MH_MESHPOOL_SIGNIN`).
- **Safer terminal install.** `install.sh` and `install.ps1` now install the latest release, checked against its `SHA256SUMS.txt`, instead of the newest code on main. `MESHPOOL_REF` still installs a branch for testing.
- **Plainer words.** "meshpool" is lowercase everywhere, setup no longer quotes a discount it cannot back, and several tooltips now say only what the app does.
- **Optional command check.** `MH_COMMAND_JUDGE=1` lets a quick safety check run harmless commands without a card. It is off by default. It can only skip a card: deny rules, guards and delete checks still apply.
- **More slides drawn from the slide library.** Two to four text blocks side by side, roadmap timelines and agendas can now be drawn from library layouts, and layouts whose words sit in groups can be read. Each library slide is still measured against meshpool's own drawing and is used only when it is at least as good.
- **A stricter check on library slides.** A library slide is no longer used when it breaks a density rule that meshpool's own slide keeps.
- **Better icon matches.** The library's 299 icons are tagged by meaning, so a library icon is found for half of common slide meanings (was 11%). A deck keeps to one icon family.
- **Chart styles for more chart kinds.** 13 of 24 chart kinds take the library's colours and gaps.
- **Share one library across a company.** `meshpool library export` and `meshpool library import` move your own library, and `MH_SHARED_LIBRARY` points every user at one shared library. The built-in library is never exported.
- **The built-in library as a download.** With `MH_LIBRARY_ASSET_URL` set, the app downloads the library, checks it and uses it. Off by default.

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
