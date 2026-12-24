One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.53**
- **It includes 0.0.52**, which was not published on its own: asking from any app with Ctrl+Alt+M, talking instead of typing, decks on your own template, and more. The [release history](https://github.com/hamzaziada4422/meshpool-harness/blob/main/docs/RELEASE_HISTORY.md) lists it all.
- **It works without stopping you.** A new installation starts in Skip permissions. It still asks before real destruction (a database, a whole folder elsewhere, a disk, cloud resources, work that is not committed) and before something private leaves your computer. Deleting one file in the chat's folder does not ask, and Undo brings it back. Choose another mode under the message box or in Settings. If you already chose a mode, yours stays.
- **It never answers for you.** A real question from meshpool always waits for you, in every mode, and the app never writes a message in your name.
- **A new, quieter look.** Your chats are on the left, and Home shows three example decks to start from. There is one search over your chats and your code, one set of buttons and icons, and one line for thinking. The work log and the calendar are gone.
- **Finished files stay where they are.** A clean-up could move a file you had asked for into a hidden folder. It no longer does, and every file the reply names has a card.
- **Bring any PowerPoint file and change it slide by slide.** Ask for less text, a new title or your logo in your own words, in English or Arabic. "Make this slide lighter" now makes it lighter.
- **Decks are read against your own table.** Sentences that rank, compare or count are checked against the rows, and a correction is made only when a second reading agrees. "The five best" on a slide are the five best in your file. Growth rates run over the real years, a unit is written once, and scores are no longer added up. It is still a model: read the figures before you send a deck.
- **Say what goes on each slide and that is what you get.** "Slide 1: ..., slide 2: a table of ..." is followed slide by slide, in English, Arabic, French, German, Spanish and other languages, with no extra cover or closing slide.
- **Strategy pages that look right.** SWOT and two-by-two pages keep their four quadrants, and a process with many steps stays readable.
- **Text no longer runs into other text or breaks inside a word.** This covers drawn shapes, tables, Venn slides and Arabic slides, whose margins, table columns and bar charts now follow the right-to-left page.
- **Workbooks open tidy.** Charts no longer cover figures or notes, a wide sheet prints on one page, and the preview shows the charts and says when there are more columns.
- **A misspelled formula is caught.** A workbook with a function Excel does not have goes back for repair before you get it.
- **Letters and memos read as asked, and come faster.** One page means one page. What only you can fill in is left as a clear blank. A second reader looks at each new letter, memo or document once, and there is one repair, not a chain of them.
- **Plain replies.** A reply says what you got and what was assumed, not how the app checked it.
- **Download what a reply made as one zip.** It holds the files the chat made. A file of yours that it only read is left out and named.
- **Files you attach stay on the message**, and are sent again when you change it.
- **Copy a reply into Word, Outlook or Google Docs with its formatting.** Lists, tables, footnotes and formulas in a reply are drawn properly.
- **A website made of several files opens in the preview as one page**, with its styles, pictures and links between pages.
- **Green, amber and red stay green, amber and red** on a slide, whatever the deck's own colours.
- **More of the app is in Arabic**: the steps, the checks, the notes in a chat, the sidebar and the Appearance page. meshpool answers an Arabic message in Arabic from its first line and gives a new file an Arabic name.
- **A chat no longer stays on "Working" after the work is done, and Stop ends it.**

**Known issues**
- A deck takes minutes, not seconds, and a long one can take more than ten.
- Arabic is a draft: a native speaker has not reviewed it yet. Most of Settings, apart from Appearance, is still in English.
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
