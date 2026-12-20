One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.43**
- **Fewer questions in the chat's own folder.** A chat you start without choosing a folder works in a folder meshpool makes for it. That folder is now treated as meshpool's own, so the agent can create, change, overwrite and delete anything in it without asking, on every computer. Before, Windows (which has no sandbox) asked for one yes per chat, and deleting a file the chat had not made asked everywhere. Running the folder's own checks no longer asks either. The agent is told at the start of the chat that the folder is its own, that throwaway files go in tmp/, and that results go at the top of the folder.
  - Still asked: using the internet, installing software, anything outside this folder in your home folder, meshpool's own permission files, and every step when Settings is set to "Ask before every command and change".
  - Folders you choose yourself keep the rules they had.
- **meshpool manages its own storage.** A storage limit, 15 GB by default, covers everything meshpool keeps on your computer.
  - Temp files in chats' own folders (tmp/, caches, files named tmp_* or *.tmp, meshpool's working copies) are deleted once the chat has not used them for 6 hours. A running chat's temp files are never touched.
  - Temp folders left in the system temp folder when meshpool crashed or was closed by force are now deleted. Before, they stayed until the computer cleared them.
  - Over the limit, meshpool deletes more temp files, then the oldest Undo copies, then the window cache, until it is back under 90% of the limit.
  - Your outputs (decks, workbooks, documents, PDFs, pictures, data and code), your chats and the files you attached are never deleted automatically. When only they are left, the Storage card says so and leaves the choice to you.
  - Settings, Your data, has a new Storage card: choose the limit (5 to 100 GB, or no limit), turn automatic temp cleanup on or off, see what the last cleanup freed, and clean up now. Cleanup runs when meshpool starts and every 20 minutes.
- **Your example, followed to a T.** Attach a deck or a model and say to follow it ("same as this", "use this as the example", "follow the attached template") and meshpool now copies it instead of borrowing its look.
  - A deck keeps the example's slides in their order, with the same layouts, boxes, colours, fonts, charts, tables, pictures and footers. Only the words, the chart data and the table rows change. A slide can be used twice, for example two chart pages modelled on one, and any slide the new content does not need is left out.
  - None of the example's own content is left behind. A text box with nothing new to say is emptied, and a chart the brief has no numbers for is removed rather than kept with the example's figures. The reply says how many of each.
  - A model keeps every sheet, formula, format and layout. Only the typed-in inputs and the labels (company name, titles, years) change, so the example's own formulas work out every output. Inputs the brief gives no number for are listed in the reply, and so is any formula that ends in an error after the change.
  - Nothing is made up to fill the example's boxes. Every figure on the new slides is one you gave or one worked out from yours, and meshpool checks this before the deck is written. A date or an audience you did not mention is left off, and a table column with no figures is taken out. Any figure that still cannot be traced to your material is listed in the reply.
  - The words are checked as well as the figures. Each statement on the new slides is checked against your material. Anything it does not support, such as a cause, a plan or a comparison carried over from the example, is rewritten from what you gave, and anything still in doubt is quoted in the reply.
  - Charts are drawn the way the example drew them. A waterfall is rebuilt from your steps, with each bar floating at the running total and falls shown in brackets. An axis the example fixed moves to fit your figures, value labels show your numbers, and a chart over time ends at your latest period.
  - Text longer than the example's is set smaller to fit the room the example's text took, and a row of columns keeps one text size.
  - In a model, a value worked out from yours (for example, a 2026 base from 2025 revenue and growth) is computed by meshpool, not by the AI. When the years move, the base year moves with them.
  - The varied slide layouts below apply only when there is no example to follow.
- **Slides no longer look alike.** A deck's chart-and-insight slides now take turns between three layouts: insights in a side panel (which swaps sides from one slide to the next), a row of insights under the charts with the key figures in a strip on top, and a notes column beside the charts. A process slide that follows a slide of cards is drawn as a row of chevron phases with its figures in a band. Each layout is used only where its text fits at full size; otherwise the next one is tried.
  - Fixed: a slide with three charts could fail to draw, and four insights could run past the side panel.
- **Smoother scrolling in chats.** Scrolling up a chat no longer jumps 40 to 120 pixels at each message as older messages are drawn. This affected the Mac app most.
- **A simpler Plugins page.** It now opens with bundles (Finance kit, Legal, Sales and others), each with its own on/off switch. Connected services have their switch too and show their real logos. Clicking a service to connect goes straight to its sign-in. The more than 160 single skills are one line on the first view and a searchable list with switches under Skills.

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
