One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta: when something breaks, click **Report this** next to the error.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.36**
- **A DCF in minutes, and always a file.** The DCF is now built with a tested model kit: history from the statements, every forecast cell a live formula, WACC, both terminal values, sensitivities, comps, precedents, a football field and checks, written in seconds and then filled with researched inputs. If a DCF request ever ends without a model, meshpool builds the workbook itself and lists in red on the Cover what is still to research, then gives the agent one short turn to research those inputs and rebuild, so you get the finished model.
- **The file you ask for is always saved.** If a turn that asked for a workbook, document or PDF ends without one, meshpool asks the agent once more to save it. If it still does not, meshpool saves the agent's reply as the file itself (tables become a workbook) and says so. A deck is never faked: you are told plainly to resend or switch agents.
- **Bypass permissions: work that never stops to ask.** A fifth access mode, next to the send button and in Settings. Nothing asks, not even before deleting a database, rm -rf, a force push or deleting cloud resources; only your never-allow rules still stop it. An agent that stops to ask "shall I go ahead?" is told to carry on with the sensible option and say what it assumed. No approval card or question ever appears in it, from any agent or sub-agent, and read document and the other office tools read files in any folder. It covers every agent: Codex and Claude Code run in their own full-access modes with no sandbox, and Codex, Claude Code, Hermes and the built-in agent can read and write any folder you name. Turning it on takes two danger confirmations, and new chats then start in it. From the terminal: `meshpool --dangerously-bypass-permissions`. Use it only on a computer and accounts you can restore.
- **Slide masters and layouts in PowerPoint.** meshpool reads the deck's slide masters and layouts and changes what every slide shares in one place: a footer, logo text, a colour band, the title font or colour. It adds, changes and deletes shapes on a master or a layout, asks before deleting one, and Undo in the panel takes back what it added or changed.
- **Terminal growth stays a judgement, with its sensitivity.** The DCF argues its terminal growth (long-run inflation plus real growth in the model's currency, below the discount rate), states the rate and why on the Cover, and centres the WACC by terminal growth grid on it. meshpool gives a reference for the currency (2.5% in developed-market currencies; up to 5% for an emerging market in its local currency, never above long-run nominal GDP and at least one point below the discount rate), and a rate far from it is flagged so the Cover explains the gap.
- **Cover values that pointed at another tab as text now show their numbers.** A cell holding a reference typed as text (such as `Valuation!$B$58`) is turned into its formula when the turn ends, recalc_and_read and check_workbook name it, and the rubric fails a workbook that still has one.
- **DCF checks.** The summary PDF prints its title once. A workbook whose valuation dates differ between tabs is sent back until every date links to the one valuation date cell. A cell that shows a reference typed as text (such as `Valuation!$B$58`) instead of a value is sent back too.
- **You can see what meshpool is doing.** While it works, a moving status line sits at the top of the reply and names the step: reading your file, searching the web, pulling company data, building the model, drafting 6 slides. It appears the same way in the Excel, Word and PowerPoint panels. Settings > Motion > Reduce now stills every animation in the app.
- **Faster one-slide decks.** One- and two-slide decks skip the full analysis stage and, unless you ask for a comparison, the peer set.
- **Long builds finish inside the spending limit.** When a task has used most of its limit, meshpool finishes the file it has, runs one last check and answers with what is done and what is open, instead of stopping mid-build with "Spending limit reached". Send "carry on" to finish the rest.
- **Company logos from sites with an incomplete certificate.** Some company websites (CI Capital's, for one) leave out part of their security certificate. Browsers fill the gap; meshpool's logo finder now does too, so "with the CI Capital logo" puts the logo on the deck instead of saying none was found.
- **Long chats the model service refuses carry on.** When the model service keeps refusing a very long session, meshpool shortens the older tool outputs once and continues, instead of stopping the task.
- **No leftover browser process.** If the browser meshpool uses crashes, its helper process now exits and cleans up after itself instead of keeping a CPU core busy.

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
