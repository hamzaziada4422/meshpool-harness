One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**The same models, the same results, for less.** meshpool runs the models you already use and spends less to get the work done. On the same model it solved 326 of 357 benchmark tasks against Codex CLI's 322, at 0.51x to 0.94x of Codex's cost per solved task, and it was faster on five of the eight suites. A harness is only the best when it is good on quality, price and speed together, and that is what meshpool is built for.

**The best of each open-source agent, in one agent.** meshpool takes the strongest layer from each project and puts them together:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Pi, Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.26**
- **Setup asks for your meshpool API key only.** First run, `meshpool setup`, the model picker, Settings and the Agents page no longer offer the ChatGPT or Claude sign-ins. A setup that already runs on another API key or a ChatGPT sign-in keeps it, and Settings, Models and providers still takes any OpenAI-compatible key.
- **Bring your memory with you.** Memory, Import memory reads a meshpool export, a list copied out of ChatGPT's or Claude's memory, or a JSON file. A meshpool export goes straight in; anything else waits in the review tray for you to confirm, and lines that look like secrets or instructions are refused. No model reads the file.
- **ECC engineering skills built in.** 17 skills from Everything Claude Code (test-driven development, verification, security review, API and backend patterns, Python, Postgres, migrations, git workflow and more) come with the app and are on by default; the agent finds and loads one when a task matches, or you name it with `$ecc-...`. Its 13 sub-agents (planner, architect, code and security reviewers and others) are one switch away in Settings, Plugins.
- **Full access now works like Claude Code's auto mode.** It works on its own until the task is done and stops only for two things: a question it cannot settle itself, or a delete that Undo and git cannot bring back. Deleting a build or dependency folder, a file committed in git, or anything Undo keeps a copy of goes ahead; deleting your untracked files, throwing away uncommitted work Undo does not hold, a force push or a DROP TABLE still asks. sudo, installs and scripts from the web no longer ask in Full access, and the agent no longer stops mid-task to ask "Shall I proceed?".
- **Long tasks run to the end.** The 200-step limit per reply is gone (Settings, Max steps per reply, still sets one). A task that is reading its way through a big codebase or the web is no longer told to "converge" or have its tools cut after a few minutes; that only happens when it keeps repeating calls it already made. A question about your code is no longer treated as a 30-second quick question, and in Full access a short outage of the model endpoint is waited out for up to 15 minutes.
- **A code review before anything ships.** Before a push, a pull request, a workflow run, a release, a package publish or a deploy, [Open Code Review](https://github.com/alibaba/open-code-review) reviews the change on your own model and key. Serious findings (critical or high) hold the step back so the agent fixes them first; lesser ones come with the result. Turn it off with `MH_PRE_CI_REVIEW=0`.
- **It waits for GitHub Actions.** After a push, a new pull request or a workflow run, meshpool waits for the GitHub Actions runs it started (up to 30 minutes, `MH_CI_WAIT_MIN`) and gives the agent the result, with the failed steps and the end of their logs, so it can fix a red build without being told. Stop ends the wait at once.
- **No more LibreOfficePython crash windows on a Mac.** meshpool now runs LibreOffice the way Hermes Agent does: only the plain convert command, with a fresh profile each time, and never LibreOffice's own Python, which crashed on some Macs and put up a crash window each time. Every agent (meshpool, Hermes, Pi, Codex, OpenCode) gets the same dependable `soffice`, and conversions in the project work whether or not the step was asked about first.
- **Scroll up while a reply is coming in, and it stays where you put it.** The chat no longer pulls you back to the bottom with every new line or card. When something needs your answer, the button at the bottom says so, and the chat follows again once you scroll back down.
- **Your words drive the slides.** The slides engine now builds from what you wrote, with the agent's own notes second, and a slide count you give wins. Before, it worked from the agent's summary of your request. This holds for Hermes, Pi and Codex too.
- **Deal decks and models built on real numbers.** Ask for an LBO, a take-private or "what returns we'd get buying at 10x with 5x debt", and meshpool builds the Excel model in code from your terms: operating model, debt schedule with a cash sweep, IRR and MOIC grids by entry and exit multiple, comps and a football field. The model is asked only for the assumptions, each with its source, and every other number is a live formula. A deal deck builds that model first and takes every number from it. Comps come from each peer's latest 10-K and the last market close, cited row by row, and a peer with no filed figures is left out and named, never made up. Before, an LBO took 50 model calls and still failed its own checks, and a pitch book quoted returns from a web tutorial.
- **The deck you asked for.** When you ask for slides, the slides engine builds them on every route, never the agent writing python-pptx itself. The exhibits you name are in the deck, one slide means one slide, and "a few slides" means four, not ten.

**What it does for you**
- **Code.** It reads your project, makes the change, runs the tests and shows every edit as a diff you can undo.
- **Office work.** Real, editable Word, Excel (with live formulas), PowerPoint and PDF files. Decks are built with native charts and diagrams, can use your own slide library, and are checked for layout, contrast and numbers before you get them. Anything it could not check is shown as not checked.
- **Research and data.** Web research with sources, and answers and charts from your own files.
- **Any model.** The meshpool endpoint, or your own OpenAI-compatible key. The model chip names the model you are on, and Usage shows what you saved against provider list prices.
- **On your computer.** Your files stay with you, it asks before anything risky, and LibreOffice, a browser, Python and Node come inside the app. meshpool is open source under the Apache 2.0 license.

**Install**

| Computer | Download |
|---|---|
| Mac with Apple silicon | Meshpool.dmg |
| Mac with Intel (macOS 11 or later) | Meshpool-Intel.dmg |
| Windows 10 or 11 | Meshpool-Setup.exe |
| Linux, 64-bit (glibc 2.35 or later) | Meshpool-Linux-x64.tar.gz |

meshpool is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. On first launch, paste your meshpool API key ([meshpool.ai](https://meshpool.ai)) or sign in with ChatGPT. Step-by-step help with pictures: [setup guide](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/SETUP.md). Every earlier release: [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md).
