One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.44**
- **Sign in with your meshpool account.** Setup offers **Sign in with meshpool**: you log in on meshpool's page, click Allow, and the app gets its own key. There is nothing to copy or paste. The app turns this on by itself wherever meshpool's sign-in service supports it (staging today, production once meshpool enables it there), and from then on signing in is the only way to connect a meshpool account. If the key is revoked on your API keys page, the chat says your sign-in has ended and offers **Sign in again**. Settings, Account and models has the same button.
- **Updates download where they failed before.** When the app could check for an update but not download it ("Could not download the update (URLError)"), it now downloads through the computer's own network tools, and the message says what failed. If 0.0.43 shows that message, install 0.0.44 once from the download links below; later updates then install by themselves.
- **Slide polish from a live board deck.** We built a 10-slide board deck end to end, rendered every page and fixed what a partner would have sent back.
  - A chart no longer draws a "−72%" arrow from a total market down to its own premium segment. A segment is a share of the total, not a fall from it, so that arrow is left out.
  - A challenge matrix whose AI draft put text under the row-header column is now drawn as the full matrix. Before, the slide fell back to a plain list that lost two thirds of its content, showed stray `**` marks and left most of the page blank. Each row keeps its icon, and every row of a slide uses the same kind of marker.
  - A score total in the text now matches the Harvey balls it describes. "Acquire scores 18 of 20" over balls that add to 17 is corrected to 17.
  - The closing panel of an argument holds its own words, so the panel and its text move and edit as one object.
  - On the executive summary, each point's page reference now cites the slide that proves it. Before, point 3 cited the pages of section 3 even when it was proved on slide 6. The summary's numbers, points and page references also line up with the page grid.
  - A second round on a fresh deck: no "+29 pp" arrow to "All other brands", 42% beside a sourced 58% is no longer flagged as unsourced, table headings no longer break mid-word in a narrow column (the tables get the width they need), the agenda no longer cuts a title mid-phrase and every point has its pages, "£200m a year" that was really two years of growth now says "over two years", and a risk table keeps a row whose size the source did not give (marked "not reported in the source").
  - The AI is told not to supply a yardstick your sources do not give, such as a hurdle rate, a cost of capital or an industry average, and not to plot a margin beside returns on capital as if they were the same measure.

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
