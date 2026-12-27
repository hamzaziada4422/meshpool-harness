One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.55**
- **Finance work is thought through before it is written.** For a loan, a buyout, a merger, a budget, a reconciliation or a model to be checked, meshpool first settles the answer, tries to prove it wrong, says when the brief contradicts itself, and only then writes the pages. It has a short guide for each of these jobs.
- **A new deck is written slide by slide by the model itself, which then looks at every page.** Charts show the real scale, limits are dashed lines, tables line up, and nothing is squeezed at the foot of the page. A deck of your own is changed in place and keeps its look.
- **The app gets out of the way.** meshpool no longer sends right work back for taste or house style. What is really wrong in a file goes back once, all together, and a figure that stands in your own file is told to you and never changed.
- **Fewer ordinary requests are refused**, such as reading a workbook with a script or changing one cell of your own file.
- **Long work ends.** The model has room to think and keeps its thinking from step to step. A long file is written in parts, and a job you stop goes on where it was.
- **Short questions in a chat full of files get the full time.** "Should we take it?" after a loan paper was treated as a thirty second question.
- **Your files stay yours.** In your own workbook only what you asked for changes: colours, widths, filters, merged cells and hidden sheets stay. Numbers written the French, German or Arabic way are read as they are meant.
- **A page photographed askew is read line by line.** Before, a label could stand beside the figures of the next row. Arabic pages are read at two sizes, and the model is shown where they differ. Where only one reading closes a printed total, that figure is used, and the other one is shown beside it. If a figure in the finished file still differs from what the app read, the reply says which one to check. The reader is in the Windows and Linux apps. A message with such photos takes a little longer to start. The Mac app has no reader of its own, so there the model looks twice.
- **Arabic pages read from the right**, in Word, PowerPoint, the preview and the PDF, with tables, bullets and charts.
- **Finance services stand first in the list of connectors**, each with its own logo, what it gives and the licence it needs. New cards: LSEG, Aiera, Chronograph and Egnyte. LSEG and PitchBook ask for a client ID from the vendor, and the card shows the steps. Asana moved its service to a new address, so it needs to be set up once more.
- **Plain workbooks come formatted**, with units, sources, checks that say what they compare, and pages that print.
- **A reply that says "done" is checked against what was done.** If nothing changed, meshpool says so under the reply.

**Also new, from 0.0.54, which was not published on its own**
- **Pages no longer jump when you scroll.** This covers chats, also while a reply is written, and every page, tab, settings section, preview and side panel.
- **"Download all" and Download work on every reply**, after a restart too.
- **A forked chat keeps its files**, and after a crash no message is shown twice.
- **Text size works everywhere.** Settings, Appearance, Text size changes chats, sidebar, menus and pages.
- **The app is in English.** The Arabic interface was a draft, and it is gone for now. If you had chosen it, meshpool opens in English. meshpool still writes in Arabic when you write in Arabic or ask for it.
- **0.0.53 brought** the quieter look, no needless questions, and changes to a deck slide by slide. The [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md) lists it all.

**Known issues**
- The finance work was tried with a small test model. The default model has not been measured on finance work yet: read a paper or a model before you send it on.
- A deck takes minutes, not seconds, and a long one can take more than ten.
- The last check of a deck reads what can be worked out from a table. In a deck with no table and no document of yours, facts come from the model or its web sources: read them before you send it.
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
