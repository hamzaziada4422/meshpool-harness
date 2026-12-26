One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.54**
- **Pages no longer jump when you scroll.** On Plugins, Memory, Recap and other pages, a small turn of the wheel could throw you to the end of the page, because the rule that keeps a chat at its newest message was at work on the pages too. We turned the wheel over every page, tab, settings section, file preview and side panel, in the engine the Mac app uses as well, and each one moves by what you turn.
- **"Download all" and Download work on every reply.** After you added a message while meshpool was still working, the first reply's button said "That reply is no longer in this chat". In a chat left alone for a while, a button could also save another reply's files. Each button now finds its own reply. Download also keeps working after a restart for a file saved outside the chat's folder, and for a chat whose folder you took off the list. If a reply is really gone, meshpool offers all files of the chat.
- **A last check of every statement on a slide.** When a deck is made from a table, meshpool now works out each statement on your own rows before you get it, from the first row to the last, in the title, text, tables, charts and notes. A wrong figure or ranking is put right from your table, and a statement your file does not bear out is taken out: an invented date, a committee nobody mentioned, rents that are "about to rise". The source line names your file, not one that was never given. The reply says when it changed something. A recommendation is still a recommendation: read the deck before you send it.
- **What the assistant assumes is no longer taken for your data.** The request it writes for a deck was read back as if you had attached it, so a figure it had made up could pass every check.
- **A deck made from a letter, memo or report is read against it**, line by line. A line that two readings both find nowhere in the file goes.
- **A forked chat keeps its files.** The replies in the copy have their files and download buttons, and it carries on with the same kind of tools as the first chat.
- **Escape stops the work** also when a file is open at the side.
- **After a crash, no message is shown twice.** If meshpool closed just as you sent the first message of a chat, the message could come back double.
- **Text size works everywhere.** Settings, Appearance, Text size changed about one text in ten. Large and Small now reach the chats, the sidebar, the menus and every page.
- **A file you ask for by name always has its card**, also a .txt or .json when the reply only says it is done.
- **Smaller things that looked wrong are straight**: the message box keeps its top line when you scroll up, the pictures on the start page stay still, and the steps in Settings, Office apps have room in a smaller window.
- **The app is in English.** The Arabic interface was a draft, and it is gone for now. If you had chosen it, meshpool opens in English. meshpool still writes in Arabic when you write in Arabic or ask for it, and an English request gets an English answer and an English file, also when the file you attach is in Arabic.
- **Arabic chat names read from the right**, and the menu button no longer covers their first word.
- **0.0.53 brought** the quieter look, no needless questions, and changes to a deck slide by slide. The [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md) lists it all.

**Known issues**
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
