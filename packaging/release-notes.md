One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.40**
- **Decks built around what they are for.** Before any research or slide, meshpool now reads the request the way a partner reads a new engagement: who reads the deck, the decision in front of them, the one question they need answered and the questions they will ask, in order. That reading shapes the storyline, the writing and the review. A deck for an investment, credit or deal committee is now a decision deck that takes a position with its deciding number. Before, a request such as "a valuation deck for our investment committee" was treated as an explainer, and the deck was told to recommend nothing. A valuation for a committee now follows the committee's questions: the value against the price, what drives the cash flows, the discount rate, the bridge to value per share, how sure the value is, what the market implies, and the recommendation. A results deck still reports and does not invent a decision.
- **Exhibits that make the point.** A sensitivity grid's takeaway now says which assumption moves the value most ("WACC moves the value $6.08 a share across the grid; terminal growth only $0.32") instead of explaining the colours. The colour legend moves to a footnote. From a DCF workbook, the free cash flow page is now a chart of cash flow by year, with the change from first to last year marked, beside the EBITDA margin that drives it. Before, it was a 16-row table. The market check is now a chart of the DCF value against the market price, with the gap marked, beside the share of that gap a plausible move in each input closes. Its title says whether any one input closes the gap. Before, it was two tables, and the title said the leading input "explains most of the gap" even when it closed less than half. The model review page now says which points to settle first. Every table in a deck now has the same consulting look: rules between rows, no grey bands and no shaded first column. Before, each table took a different style from the library. A title that would fit on one line is no longer split into two half-width lines. Long labels on a bar chart shrink to fit their rows, so the renderer no longer hides every second one.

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
