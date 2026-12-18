One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.42**
- **Decks in a consulting house style by default.** Every deck now uses the page grammar of a strategy-consulting exhibit, taken from the consulting decks we were given as the bar. It keeps your own colours and fonts, or your company template's.
  - Titles read "Topic | message", with the topic in your accent colour. A title drops its topic when the topic would force words to be cut.
  - Panel headings are set in the accent colour over a hairline, with a short accent mark under the words.
  - The takeaway across the foot of a page is an outlined banner, not a grey box. A flag marks a decision to take and a lightbulb marks an insight.
  - The closing column of an argument, such as the impact column of a case example, sits on a light tint.
  - A case example is drawn as three columns: Context, Actions taken and Impact.
  - A page can carry a strip of typical impacts under its exhibits: two to four figures, each with one line saying what it measures.
  - The executive summary is numbered cells with the evidence beside each claim. Before, it had a row of chevrons.
  - To keep the 0.0.41 look, set MH_HOUSE_STYLE=classic.
- **Better use of icons.** Short column headings such as "Context", "Actions taken" and "Impact" now carry a small badge that matches their meaning: a book, a checklist and a trend line. A row of columns gets a badge on every column or on none, so one column never has a picture its neighbours lack. A heading that is a sentence, or a chart or table heading, gets no badge.
- **Charts and tables like a consulting exhibit.**
  - A stacked column chart of years can show each segment's growth rate in a column beside the last stack ("CAGR 2022–2025": +21%, +9%, +2%), worked out from the chart's own figures.
  - It can show one or two rows of figures under the axis, such as the number of customers each year.
  - Segments can be labelled with their value and share ("60 (34%)") where both fit.
  - Option matrices scored with Harvey balls are drawn as light cells with the option name inside, with a Strong, Partial and Weak key under them.
  - Tables fill their space instead of leaving white under the last row.
- **Fixes.** A slide library component that would have drawn an empty dark block is no longer used. Labels in an option matrix are now written into their cells, so they move and edit with them.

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
