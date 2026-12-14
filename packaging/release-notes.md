One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.35**
- **Slides sketched before they are drawn.** Each slide is first sketched: where the exhibit and the notes go, what the exhibit is (a process, a matrix, a comparison, a row of figures), how many parts it has and which icon each part needs. Every slide library is then searched for layouts with exactly that structure and part count, words in every part and a plain look. Layouts drawn as pictures (birds, roads, staircases), with ornaments, or with sample-data marks are never used. `MH_SKETCH=0` turns it off.
- **More library layouts kept.** A library layout that leaves space is no longer swapped for a built-in slide that leaves as much or more; the rewrite fills it instead. On our 20 test decks, whole-slide library layouts went from 14 to 18 and the decks' findings from 426 to 420. Library layouts are drawn open on white like the built-in slides, with no tinted panels (`MH_PANEL_BOXES=1` brings them back).
- **Hermes does Excel, Word and decks.** Any chat that asks for a DCF, a model, a workbook, a Word document or a deck, or to read, fix or change one, moves to Hermes. Hermes writes workbooks and Word files itself with live formulas or real Word styles and checks them until they are clean. Decks are built through meshpool's slides engine, so the slide libraries, the icon libraries and every deck check still apply; without Hermes, a deck stays on the chat's own agent. `MH_DCF_AGENT=meshpool` keeps every chat on its own agent.
- **DCFs to a house standard.** Every income statement and balance sheet line from the audited statements with totals as formulas checked against the printed totals, a revenue build, fixed asset and per-year debt schedules, WACC with free cash flow discounted at it, a valuation date of today, terminal value two ways, sensitivities and a checks tab. The statements are fetched first (`fetch_financials`, also for a report you upload), then Meshpool's research pack.
- **Meshpool's own workbook builders are removed** (make_spreadsheet, dcf_from_scanned, spread_from_scanned, ask_md, excel_build, excel_verify). A scanned or PDF report is spread into Excel with `fetch_financials`.
- **Icons where they mean something.** One model call per deck picks a concrete icon for each step, row and figure. Next steps, process steps, figure rows and the agenda now get icons in place of numbers when every item has a clear match, and up to six per slide (raised from four). Library layouts get an icon on each part, in the place of its number (the layout's chevrons and discs stay), roadmaps one over each milestone, and an icon found for a noun is drawn as that object in every icon set (a balance stays a balance, a phone is never a missed call).
- **Failures said plainly.** When the model service refuses Hermes (the account's budget or credit is used up, or the key is wrong), the chat now says so and what to do, and keeps the files made so far; before, the reply just stopped. Hermes only says a check passed when its last run passed and names what is still open, never invents a name, place, figure or event in a Word document, keeps a document to the page length asked for, and stops a deck after two rounds of fixes instead of rebuilding it again and again. Word headings are black unless you ask for a brand colour.
- **Scanned reports read much faster.** The audited reports behind a DCF are read side by side instead of one after another, and a notes page your model reads no longer also waits for the slower local reader (statement pages are still read both ways and checked). With a model that cannot look at pages, only the notes a valuation uses are read. The progress line says which report it is reading.
- **The online slide library.** The app fetches the public slide library into its data folder and searches it with the built-in one and yours.
- **Skip permissions mode.** A fourth mode in the chat's mode picker, shown in red. The agent never asks before ordinary steps. It still asks once before real destruction: dropping or deleting databases, deleting the home, root or working folder or a folder outside it, force pushes to shared branches, losing uncommitted work, formatting disks and deleting cloud resources. Picking it makes it the default for new chats.
- **Scrolling that keeps your place.** The Memory page no longer jumps to the top after a pin, edit or search, keeps the row you are editing while you scroll, and opens each tab at its top. A settings page redrawn in place keeps its scroll position.
- **Links open in your browser.** A link you click opens in your default browser; the agent's own browsing stays in its Chromium.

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
