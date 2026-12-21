One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.50**
- **Redesign a whole deck from PowerPoint.** Ask the meshpool panel to restyle, uplift or redesign a deck (for example "make it look like a McKinsey deck with icons") and it rebuilds every slide with the deck engine, then puts the new slides in place of the old ones, with Undo. Before, it edited slide XML by hand, and PowerPoint refused the result ("InvalidArgument").
- **Slide edits in the panel no longer fail with InvalidArgument.** Before a slide goes back into PowerPoint, the panel puts its XML in the order PowerPoint expects, fixes duplicate shape ids and empty text boxes, and stops a reference to a picture or chart the slide does not have. If PowerPoint still refuses, nothing changes and the reason is given in plain words.
- **The panel researches and edits in Excel, Word and PowerPoint.** The panel's guide now tells the agent it can look up figures on the web, write them into cells with their source, and change the open file itself, so it no longer answers that it cannot edit the workbook.
- **Fuller slides.**
  - A chart of two or three short bars stands up as full-height columns, so it no longer sits in the top third of an empty panel.
  - Horizontal bars no longer become thin slivers.
  - Process columns show each step's points and icon, each step in its own full-height panel.
  - Whole sentences in bold are no longer drawn all in the accent colour: only their figures are.
  - A matrix axis label no longer breaks ("Hig h").
  - A slide rework that throws away most of a slide's evidence is not kept.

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

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, sign in with your meshpool account ([create one at meshpool.ai](https://meshpool.ai)). There is nothing to copy or paste. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
