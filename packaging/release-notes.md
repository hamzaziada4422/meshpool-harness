One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.37**
- **No firm name or logo you did not ask for, guaranteed.** Every deck and Word file now goes through a fixed last check before you get it, whatever the model wrote. It removes logos, and any bank, broker, adviser or client name on the cover, footer, header, notes or a "prepared by" line, unless you named that firm in the chat or set it in Settings > Company. A deck or template you bring keeps its own logo and firm name. A name remembered from an earlier chat or a test, such as CI Capital, can no longer appear. A firm you asked to research can still be cited as a source.
- **No more "Not finished" on steps that ran.** With Hermes, a tool step that completed (the deck or workbook is in your folder) no longer shows "Not finished: the turn ended." Every step Hermes started is closed when its round ends, and a step the agent has already moved on from is shown as done.
- **Consulting-style decks by default.** Slides carry no decorative icons unless you ask for them, so lists and steps are numbered as in a consulting deck. Every content slide uses one title size, long agenda lines no longer run into each other, and a 100% figure is no longer drawn as a full grid of squares.
- **Valuation pages drawn from your DCF.** A deck built from a meshpool DCF workbook now draws its valuation pages from the model itself: a football field against the market price, the bridge from enterprise value to equity value, and the sensitivity grids. Methods the model gives no weight to are left off. A net debt or cash bridge stays a waterfall chart instead of a row of number tiles.
- **The slide count you asked for.** "About 15 slides from my DCF workbook" came back as 4 slides because "DCF" in the file's description was read as the only slide wanted. A file you name is no longer read as a topic list, and one or two topics you name no longer shorten the deck.
- **No cut-off sentences.** Text shortened to fit no longer stops mid-phrase, as in "Cake is 51% of revenue and a mature".
- **One build, not three.** The valuation page of a deck was held back as a draft for quoting the market price beside its chart, and the agent then rebuilt 14 of 15 slides to clear it. The market price a chart is measured against no longer counts as a figure the chart must show. A finished deck with minor findings is handed to you with those findings named instead of being rebuilt, and when a deck that is not ready gets its one fix, only the slides that were flagged are redrawn.
- **No progress animation.** Making or updating a deck shows as a normal step with a plain status line and its time, instead of the animated "Making your deck" card.
- **Faster decks when reviewers are down.** A reviewer that times out is not retried on two more models, and when no reviewer could run on the storyboard the deck is not sent back to them again, so a deck no longer waits ten minutes on reviews that will not come. The deck says plainly that the review did not run.
- **Quiet, shorter deck builds.** While a deck builds, the assistant waits and replies once the file is ready instead of narrating each stage. Revision rounds stop after about six minutes and web research is capped sooner, so a 15-slide deck from a workbook takes about seven to eight minutes instead of 14 to 15.
- **Consulting style, never a consulting firm.** Decks default to a consulting look (action titles, one message per slide, no decorative icons unless you ask for them). Asking for "McKinsey style" sets the look only: no firm name or logo appears on the slides.
- **No false chart findings.** A value quoted inside the range a football-field bar spans, or a figure of a different measure in a card beside a chart, no longer holds the deck as a draft.
- **One unit across the years.** When a newer annual report's unit header was misread, its two years sat 1,000 times above the older years on Historicals (Edita FY2024 to FY2025 in full EGP beside FY2020 to FY2023 in thousands). The years both reports print now set the unit, and earnings per share is never multiplied by the amounts' unit.
- **No false failing check.** Judgement flags listed under the Checks tab (WACC range, value far from price) no longer make the audit say the master check is wrong or that a check does not tie, so the agent no longer argues with a finding that was never true.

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
