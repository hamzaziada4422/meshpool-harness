One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.46**
- **Sign in with your meshpool account, and nothing else.** Setup and Settings show only **Sign in with meshpool** for a meshpool account: no box to paste a key, and no key link after a failed sign-in. While meshpool's production sign-in is not switched on yet, the app says so plainly instead of opening an error page, and a **meshpool server: Production / Staging (testing)** choice under the button lets you sign in on staging to try it. Once production sign-in is on, the choice disappears. `meshpool login` in a terminal signs in the same way.
- **Slide polish from a live cost-programme deck.** We built a 10-slide board paper end to end, rendered every page and fixed what a partner would have sent back.
  - A chart of savings against capex for each lever is drawn as a chart. Before, a lever named "SG&A shared services" read as a "share" unit and "Energy (solar)" as a unit in brackets, so the chart fell back to a grid of figures that dropped four of the ten values.
  - Figures read "EUR 17m" with "a year" in the label, not "17 EUR m a year" beside "EUR 38m".
  - Numbered insight columns keep their words when a page is tight. Before, three of four columns were cut down to "01", "02" and "04" alone.
  - Every row of an executive summary keeps a line of evidence. Before, a tight summary cut row 01's evidence to nothing, leaving the one bare row on the page.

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

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, sign in with your meshpool account ([create one at meshpool.ai](https://meshpool.ai)): there is no meshpool API key to paste. Or connect your own OpenAI-compatible key. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
