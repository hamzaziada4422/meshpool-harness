One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Pi, Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.31**
- **Builds finish, even on small laptops and after sleep.** A deck or workbook build survives a closed chat, a restarted office engine and a laptop that goes to sleep; Stop reaches it; builds run one at a time when memory is short; a build that is lost is rebuilt at most once, and a failed save is said, never silent. When the computer stops LibreOffice or an engine partway through (most often for memory), the step is run again once and the other builds carry on; an engine stopped twice on the same request is said plainly instead of being rebuilt again. LibreOffice never opens a window and never uses another copy installed on the computer.
- **One deck per ask, and faster.** A one-slide request builds that one slide (no cover, no closing page) in a few minutes, new decks always go through the slides engine, a market-size slide keeps TAM, SAM and SOM in one currency, and a deck, paper, memo or model written only in the chat is sent back to build the file.
- **Figures you can trust, without empty slides.** A figure the agent researched is kept with its source, an assumption is labelled as one, and an invented figure is still refused. A part with no sourced figure is left out instead of showing placeholder words.
- **DCFs say when they are not ready.** A model a reviewer would not sign off is marked "Not ready to send" on its Cover, with each open point highlighted in plain words and no score anywhere in the file, and the reply in the chat lists the same points. A model is rebuilt at most four times and is not sent back for extra review rounds once the valuation engine has checked it; the check that compares the valuation with its inputs now recomputes it the way it is built, which ended the rebuild loops. Asking for a DCF of a named company goes straight to the valuation engine, a workbook given where a report is expected is answered plainly instead of failing, and a share price the first source refuses is looked up from a second. Developed-market beta and debt weight come from Damodaran's US and global tables.
- **Logos on their own.** Ask for a company's logo ("with the CI Capital logo") and it is put on the cover and the slide header: from the logo libraries, else from the company's own website. The agent can also save a logo into the folder for a document or workbook.
- **Your folder stays clean.** Only the files you asked for stay in it; the agent's helper scripts, working copies and preview pictures are put away in a hidden folder.
- **Research keeps to its time.** Searches and slow pages no longer hold a build past its budget, and model calls wait out rate limits and dropped connections instead of failing.

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([get one at meshpool.ai](https://meshpool.ai)) or your own OpenAI-compatible key. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
