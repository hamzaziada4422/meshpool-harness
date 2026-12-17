One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.39**
- **Decks that read a model like a reviewer.** A deck built from a DCF workbook now checks the model before it writes a word. It holds each key input and works out what moves the value: the break-even EBITDA margin at which the value meets the market price, what each 0.1 percentage point of margin is worth a share, and stress cases (last year's margin held, cost of capital and terminal growth moved, bull and bear). These become pages with titles that state the answer. What the model gets wrong (a margin that jumps in the first forecast year, terminal methods that disagree, balances set to zero, an old balance sheet) goes into an appendix, and the break-even becomes a gate in the next steps.
- **Consulting writing rules built in.** Titles are full sentences that state the conclusion, with every number visible on the slide. Units are written in words ("4.7 percentage points", "3.5 times", "compared with"), each chart carries a unit line with the measure in bold ("**EBITDA margin**, %, 2021-2030"), the executive summary shows the pages behind each point, commentary interprets the exhibit instead of repeating it, and only what the title names is highlighted. Icons appear only when you ask for them.
- **Better spaced slides.** Table columns always keep a gap, so a figure no longer runs into the next column's words ("5.3%U.S. Treasury"). A percentage chart given as fractions is drawn in percent instead of "0.2%". Text in four-column slides stays under its heading's size and no longer runs into the footnote, and a short peer benchmark uses the page instead of leaving half of it empty.
- **Models read without LibreOffice.** A workbook saved by a script stores no formula results. meshpool now works them out itself (named ranges, array formulas, INDEX and MATCH, dates and the rest), so a deck from such a file no longer shows "NM" or "Calculated" where the cost of capital and cash flows belong.
- **Settings that stay on the page you chose.** Switching tabs quickly could show one tab's content under another (Plan and billing under the Usage tab), because a slower page drew after a newer one. Each tab now draws into its own page and a page that is no longer current discards itself. A slow tab shows a quiet "Loading" line instead of the previous tab's content, a saved page keeps your scroll position, and every Settings page uses the same content width and card spacing.
- **Adding meshpool to Excel, PowerPoint and Word takes a few clicks, with pictures.** Settings, Connectors and tools, Office apps is now a walkthrough: click Add to Office, reopen Office, click Add-ins and then meshpool under Developer Add-ins, click Allow. Each step has a picture of what you will see and ticks itself off as it happens, Office in a web browser has its own steps, and a short list covers what to do when the button does not show. The setup guide has the same steps with screenshots.
- **A cleaner meshpool panel in Office.** The panel now looks like the meshpool app: a message box with a round send button, and everything else at the bottom beside it: suggestions, the switch for including the selection, and the changes meshpool made counted in one line (click it for the list, each with Undo). The connect screen shows the six numbers in large type with three short steps. It follows Office's light and dark themes.
- **Transcription is back.** Attach an audio or video file (mp3, m4a, wav, mp4, mov and more) and the agent reads it as a timed transcript with speakers, using the speech models your endpoint offers; nothing extra is downloaded. Long recordings are cut into parts and transcribed in parallel, and a long transcript is saved beside your other transcripts so the agent can read it in parts. From the terminal: `meshpool transcribe meeting.mp4`.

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
