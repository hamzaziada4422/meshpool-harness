One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.58**
- **Your credit shows again.** Since the service's release of 29 December 2026, 0.0.57 could not read the figures for its credit display and Settings only said "Your credit is shown on meshpool.ai". This version reads them from the service's new usage pages and shows the amount spent and the amount left again. Sending messages and the costs counted on your computer already worked.
- **Skip permissions is the starting mode.** New installs let agents work without stopping you, while still asking before real destruction and before something private leaves the computer. The checks do not catch every case. If you already chose a mode, yours stays.
- **Plan and billing, usage and limits.** Plan and billing shows what is left to spend and which limit is used up. Usage shows what was billed on each of the newest seven days with a cost, and recordings turned into text are listed there and keep to your spending limit. A reached limit stops the chat at once and says which limit it is and what helps.
- **Email addresses and US social security numbers are hidden from the model** in most chats, and restored in the answer. This does not catch everything; docs/DATA.md lists what is not covered. Code such as `row[EMAIL-1]` stays as written, and a file read with a part missing in the middle is no longer treated as whole.
- **Decks are better checked.** Pages use their room, with new page parts for comparing options and for dates. Figures are compared with their sums more often, right figures are called wrong less often, and a recommendation that breaks a stated limit is sent back. When meshpool looks at a whole PowerPoint deck, it now sees up to 32 slides instead of only the first few. On Windows, building a deck no longer ends the app, and a date given as a limit is asked about instead of being worked out as a sum.
- **Updates are safer.** On a Mac, an install or update keeps the working app until the new one has started; if it does not start, the old one comes back and the app says so. A version that failed and was put back waits for Restart to update instead of being installed again when you quit. On Windows, an interrupted update restores the previous version and says so.
- **Windows workbooks and sign-in.** Formulas in a workbook without stored results are worked out on Windows. Sign-in no longer refuses a good key because one model is not available, and a refused sign-in names the reason.
- **Faster and cleaner.** With a model that has a large window, the agent reads up to 16,000 characters of a result at once instead of 8,000. Undo looks through the folder around a command in about half the time, and the summary of a long chat can come much sooner. The effort you chose stays when a chat moves to another agent. Error details are cleaned up the same way wherever they come from. Earlier messages stay on screen after Try again, Edit, Undo and Rewind.
- **Recordings and settings.** A long recording is sent in parts; when one part fails, the next try sends only that part, and the text of a recording that breaks off says so instead of being kept as finished. An older `MH_PERMISSION_MODE` line with an unknown word, a comment or no `=` now means Ask, also beside a clear `MH_AGENT_PERMISSIONS` line.
- **A change log in plain words** is now included as CHANGELOG.txt.
- **Less thinking on routine steps** is available with `MH_STEP_EFFORT=1`. It is off unless you set it. It has not yet been measured with a live model, so it is off in this release.

**Known issues**
- Email hiding does not cover names, postal addresses, pictures, the words of a web search, or what another agent gets, including when meshpool hands Office work to Hermes by itself. Code in small letters, code with a space or quotation mark before a bracket, an address with a digit directly behind it, and an address written again behind a capitalised placeholder or terminal colour codes can still get through or stay in the text. Read docs/DATA.md before you rely on it.
- On a Mac, updating from inside the app was tested with stand-ins for the Mac programs, not on a real Mac. An update installed as the app quits starts without a window and with an empty data folder; if it fails only with our own data, the old app stays beside the new one with `.previous` at the end of its name. A new version that was installed whole and then does not start has to be installed again by hand on Windows.
- On Windows, an update that is interrupted at the moment between its two renames leaves no app in its usual place, only the old one beside it. A first install on a full disk says an earlier version was kept although there was none. An update from inside the app that needs an administrator's password does not take part in "one install at a time".
- On Windows, when the power goes off during the second in which an update moves the folders, the app may not start until Meshpool-Setup.exe is run once more; nothing is lost. Deleting the downloaded installer after an interrupted update fetches it again and waits for Restart to update.
- When the disk gives an error while old recording parts are cleaned up, a text that was just paid for can be lost. Parts of a recording that was never finished can stay on disk longer than 30 days. After a change of the speech model, a file that was read before still gives the old text.
- The comparison of slides is careful on purpose and does not find every contradiction. A long deck may not be read in time; the reply then says so.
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
