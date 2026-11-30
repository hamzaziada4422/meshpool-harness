One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**The same models, the same results, for less.** meshpool runs the models you already use and spends less to get the work done. On the same model it solved 326 of 357 benchmark tasks against Codex CLI's 322, at 0.51x to 0.94x of Codex's cost per solved task, and it was faster on five of the eight suites. A harness is only the best when it is good on quality, price and speed together, and that is what meshpool is built for.

**The best of each open-source agent, in one agent.** meshpool takes the strongest layer from each project and puts them together:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Pi, Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.25**
- **Long tasks, the OpenHands way, inside meshpool's own agent.** Each summary of a long session builds on the one before it. Before a long task ends, the agent re-reads the request and checks each requirement against its work. A finish check sends it back once when it says it is done but changed nothing that was asked for, or changed code after its last test run. Plan steps can carry notes that stay in view. None of this costs a short task anything.
- **A built-in slide library.** Every install now comes with a library of professional slide layouts, chart styles and icons, and meshpool uses a layout from it when it beats its own on the checks. Add your own templates on top in Settings, Slide library, or with `meshpool library add PATH`.
- **Native on Apple silicon again.** Meshpool.dmg is the Apple silicon app again (0.0.24 had to ship the Intel app for it). It is now built on an Intel Mac and checked file by file, so a shortage of Apple silicon machines at GitHub no longer holds a release back.

**What it does for you**
- **Code.** It reads your project, makes the change, runs the tests and shows every edit as a diff you can undo.
- **Office work.** Real, editable Word, Excel (with live formulas), PowerPoint and PDF files. Decks are built with native charts and diagrams, can use your own slide library, and are checked for layout, contrast and numbers before you get them. Anything it could not check is shown as not checked.
- **Research and data.** Web research with sources, and answers and charts from your own files.
- **Any model.** The meshpool endpoint, your own OpenAI-compatible key, or sign in with ChatGPT. The model chip names the model you are on, and Usage shows what you saved against provider list prices.
- **On your computer.** Your files stay with you, it asks before anything risky, and LibreOffice, a browser, Python and Node come inside the app. meshpool is open source under the Apache 2.0 license.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([meshpool.ai](https://meshpool.ai)) or sign in with ChatGPT. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
