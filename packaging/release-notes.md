One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.47**
- **Sign in with meshpool is the only way in.** There is no API key anywhere in the app: no key box in setup or Settings, no key fields under More options, and no other model service to set up. Settings, meshpool account shows whether this computer is signed in, with one **Sign in with meshpool** button. `meshpool setup` and `meshpool login` in a terminal sign in the same way.
- **Production only.** The Production / Staging (testing) choice from 0.0.46 is gone: the app signs in on meshpool.ai. If production sign-in is not switched on yet, the app says so plainly and opens no error page.
- **No more "Report an issue".** The Report buttons, the topbar flag and the /report command are removed. Copy diagnostics in About and updates stays.
- **A polish pass over every screen.**
  - Settings: a clear signed-in card on the meshpool account page; Plan and billing offers Sign in when you are signed out; Usage shows all five figures in one row; compact category pills on Connectors and Tools; On / Off choices instead of 0 / 1 boxes under More options.
  - Home and pages: the two first-run cards are the same size and line up with the message box; Projects, Artifacts and Scheduled tasks no longer show a second button, a single filter tab or search and sort icons when the list is empty; artifact tiles have their own icon per type.
  - Memory: Add memory sits next to the title, and import and export are in one menu.
  - Chat: the time and cost under a reply use the body font, and the reply buttons line up with the text.
  - Sidebar: More stays highlighted on its pages, and the footer shows a small **Sign in** badge instead of cut-off text.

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
