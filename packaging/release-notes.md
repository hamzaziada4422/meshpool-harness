One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.33**
- **Decks that use your slide library.** A cycle, summary, agenda or next-steps slide can be drawn from the slide templates you installed, found through a shape index of the whole library, and used only when it measures better than the built-in slide (fit, empty space, density, readable colours). The words go inside the template's own shapes, with each step's name in bold and the template's sample icons replaced by icons that mean the step. Nothing is set in capitals.
- **DCFs with a clear answer.** A DCF uses an FCFF or FCFE framework, values the business without an exit multiple unless you ask for one, and ends with a plain buy or don't-buy verdict.
- **A smaller download.** The app no longer carries the Pi agent or the speech-to-text model and its packages, and leaves out the test suites that came with its Python packages. Everything else is unchanged: LibreOffice, Chromium, Hermes, pandoc, ffmpeg and text reading from scanned pages are all still inside.
- **Pi chats carry on.** A chat started with Pi opens and continues in Meshpool Code.
- **No speech to text.** meshpool no longer transcribes audio or video. Give it a transcript instead. The transcribe-audio skill is removed from installs that never edited it.

**New in 0.0.32**
- **Builds that stop pick up where they left off.** A deck, workbook or DCF build whose engine is stopped (memory, sleep, a crash) resumes from its last finished step instead of starting again, and a build that saved its file before it stopped delivers it as a draft. Every build reports a pulse; one that stops answering is ended and resumed, and the chat that started it hears how it ended.
- **LibreOffice stays out of sight.** No LibreOffice process outlives the meshpool that started it, no window or Dock icon is left behind, and recalculating a workbook on a Mac no longer crashes it.
- **DCFs you can defend.** The workbook explains its value (drivers, calibration to the market price, tornado, returns) and checks its own substance. The country risk premium now fades in perpetuity toward each country's own long-run average from Damodaran's history, weighted by where the company earns its revenue, with every step sourced on the Inputs sheet. The cost of debt is judged against the government's own rate, a key assumption changed after the build must carry its basis, and a model that fails the same test twice in a row is not rebuilt again: the reply says what fact or decision would clear it.
- **Research that finds what matters.** A growth-driver checklist, corporate events (acquisitions, buyouts, subsidiaries) dated by their own sentence, and market data for any country, not only Egypt, feed the DCF, its Cover and the reply.
- **Tables in decks.** A deck-tables skill, and four checks that every table fits its slide, is readable and leaves no cell blank that the plan fills.
- **Plain answers when something fails.** PDF read errors, locked Word files and model filter stops are said in plain words; a footer never says all good when a check failed.

**Known issues**
- Windows: a file whose full path is longer than 260 characters may not open or save. Move the project to a shorter folder path.
- Mac: in a long session LibreOffice can still, rarely, stop with an "uncaught exception". It was not seen in our 0.0.32 tests. meshpool retries once in a fresh LibreOffice and still delivers the file.
- Mac: the deck checks measure text set in Segoe UI with a slightly wider font, so a deck can get a "text runs past its box" note that PowerPoint would not show. The deck itself is unchanged.

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([get one at meshpool.ai](https://meshpool.ai)) or your own OpenAI-compatible key. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
