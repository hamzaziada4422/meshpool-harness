One desktop agent for code, documents, spreadsheets, decks and research, on any model. This is a beta.

**Where it stands.** On the same model, meshpool and Codex CLI solve about the same number of benchmark tasks (326 of 357 against 322, meshpool 0.0.16 against Codex CLI 0.171), and meshpool cost 0.51x to 0.94x of Codex's cost per solved task. Codex solved more of the spreadsheet and office samples and was faster in our coding runs. Details: [benchmarks](https://github.com/hamzaziada4422/meshpool-harness/blob/main/README.md#how-it-compares-with-codex).

**Built on open-source agents.** meshpool borrows a layer from each of these projects:
- **Memory, after Hermes Agent.** It remembers your preferences, projects and facts across chats, keeps recalled memory apart from its replies, and shows everything it remembers on a Memory page you can edit and undo.
- **Long tasks, after OpenHands.** It writes a plan and follows it step by step, notices when a step starts looping or failing the same way and changes course, and keeps the plan, the files it changed and what went wrong early on as a long session is summarised.
- **Coding and debugging, after Codex CLI.** Its coding engine follows Codex's open design: precise patches that apply all or nothing, no edit that would leave broken syntax behind, and the last check run again after each fix.
- **Sub-agents, after Hermes Agent.** A big job is split between sub-agents that work in parallel inside your chat, with Stop and Undo.
- **Every agent in one place.** Hermes, Codex and OpenCode run in the app too, and in Auto meshpool picks the one that suits each request.

**New in 0.0.52**
- **Ask from any app.** Press Ctrl+Alt+M (Control, Option and M on a Mac) and a small window opens over what you are doing, as long as meshpool is open. Type or drop something there, add a screenshot or the text you selected, and read the answer. "Open in meshpool" moves the chat to the main window. Change the shortcut or switch it off in Settings, Appearance. Linux does not have it.
- **A calmer, tidier app.** Text, message box, cards and buttons share the same edges on every page. We opened every screen, menu and window at several sizes and fixed what overlapped, what was cut off and what was too small to click. Your chats are grouped by day, and New and Search stay in view while the list scrolls. Steps that follow each other are one line until you open them. Windows close softly, and a chat that takes a moment to open shows its shape instead of an empty page.
- **A clearer start.** The start screen suggests two first steps: connect your email, then add meshpool to PowerPoint or Excel. Each one goes away when it is done or when you close it. meshpool no longer suggests tasks from notes and readme files in a folder you did not choose.
- **Adding meshpool to PowerPoint, Excel and Word is easier to follow.** The page shows one step at a time. You can open it from the start screen, the Plugins page or Settings.
- **Connecting Slack, HubSpot, Box, Docusign and others is explained step by step.** Press Set up on the service's card: the steps have pictures, the address to register has a Copy button, and a wrong ID or a sign-in that fails is said on the card. Disconnecting keeps your client ID, so you can connect again with one click. Odoo, Shopify and Salesforce are new in the list. We tested them against stand-ins, not yet against live accounts.
- **Decks follow your template and your slide library.** Company and brand is now in the main Settings list, with your template first and your slide library beside it. The page says which template new decks use. Decks are built on your own cover, layouts, fonts, colours, logo and footer, and take a page from your library where one fits. A template you attach to a chat is used for that deck. Your colours stay as they are unless you ask for others, and titles are written to the length your title box holds.
- **Even spacing on slides.** Every page is now measured before you get it: gaps between boxes, room around text, rows of one height, headings and columns that line up, and type that is large enough to read. A page that breaks one of these rules is drawn again when there is a better way to fit your content.
- **Nothing you asked for goes missing from a slide.** A page from the slide library is used only when it has room for every date, figure and point on the slide.
- **Decks look better.** Photos you attach appear on their slide, upright and cropped to fit. Chart labels no longer print over each other, large figures stay on one line with their unit, and short pages you asked for are kept. When a page comes back empty and is written again, the deck gets the new one.
- **Opening a preview no longer moves what you are reading.** The text keeps its width and its place, and notes appear above the message box, never on top of the preview.
- **Talk instead of typing, and listen.** Click the microphone in the message box, or hold Ctrl+D (Cmd+D on a Mac) while you speak, in English or Arabic. Your words appear in the box for you to read before you send them. The speaker button under a reply reads it aloud with a voice of your own computer.
- **Edit a message where it stands.** The pencil opens the message in its place in the chat. Escape leaves it as it was, and a draft in the message box is not touched.
- **Opening Permissions no longer freezes the app on a Mac.** The page used to make macOS ask for your Desktop, Documents and Downloads folders and then wait for the answer. It now opens at once and shows what macOS answered last time. This page makes macOS ask only when you press Allow.
- **A finished deck is no longer reported as missing.** When a reply mentioned a draft name on the way, the chat could say "No slide file was made" right above the finished deck. meshpool now checks the files it delivered, and still tells you when a file it said it saved is not there. A deck made from your workbook is no longer followed by "No Excel file was made".
- **A deck request ends with a deck.** A build could run for a long time and then stop with no file when the model returned an empty plan. meshpool now asks again in a shorter way, and if that fails too it plans the deck from your own request. A build you stopped keeps its finished steps: ask again and it goes on from there, or ask to see it as it is and you get a draft file. When a reply shows slides of a deck, the deck itself is there to open.
- **A strange answer from the model no longer ends the work.** Models sometimes send a list where a number belongs, or leave a field out. Decks, workbooks, credit memos, research and the chat itself now put each answer in order as it arrives, ask again when one cannot be read, and carry on. If the model service drops out for a moment, a build waits for it.
- **You can finish a draft.** When a build stops early and leaves a draft, ask for the deck to be finished. It goes on from the last finished step, and the file is named a draft until then.
- **A deck that explains a subject explains it.** Ask for a deck about the water cycle and you get the cycle drawn as a cycle, with its stages in order, and a takeaway at the end.
- **Decks take less time.** A ten-slide deck with web research took about 16 minutes before this work and 9 to 10 minutes after it in our tests. The model is asked for shorter thinking where that is enough, slow web pages are left behind, more slides are written at once, and a slide that did not change is not tried in every layout again.
- **Figures with a source stay on the slide.** The last check of a deck could take right figures off a page when its source line named a body such as a working group or a bank, and a cycle could lose some of its stages. Both are fixed. A slide title no longer runs onto a third line, and each icon shows the thing it stands for, also when you use your own slide library.
- **A repair is waited for.** When meshpool finds a fault in a deck it has just made and fixes it, the reply now comes after the fix.
- **A chat keeps its thread after the first message.** The note that an earlier session could not be reopened appeared on new chats where nothing was wrong. The chat now carries on in the same session, and the note shows only when reopening failed.
- **A deck or workbook job ends with a file or a reason.** If LibreOffice stops while a file is being built, meshpool tries once more in a fresh LibreOffice. If that fails too, the chat says what happened. If you close meshpool during a build, it goes on from its finished steps at the next start, or tells you it could not finish.
- **Long sessions use much less memory.** meshpool now gives memory back to the computer when it is done with it, keeps fewer unused chats loaded, and no longer reads every chat again after each reply. A chat you come back to opens as before. Reading the slide library for the first time takes about a quarter of the memory it took.
- **Two chats can work in one folder.** When one of them finished, its clean-up could move a file the other had just made, even a finished deck or workbook, into a hidden folder. They now tidy up together, after the last one is done.
- **Two chats can use the browser.** The second one now waits for its turn. Before, it was told at once that another chat had the browser.
- **Scrolling in a long chat is steady.** On the way up the text could jump, most of all on a Mac, because older messages were given their real height only as they came near. Now every message has its height from the start. A very long chat also opens without holding up the window, and a page you leave stays whole until the chat is ready.
- **Your place in a chat is kept.** Scroll up in a long chat, open another page or chat, and come back to the same message. A chat you left at the end still opens at the latest message.
- **When the model is busy, the chat says so.** It shows when it tries again and when it gives up, with a Stop link. It now gives up after 5 minutes, or after 15 in the access levels that rarely ask you, and offers to try again. Scheduled tasks still wait up to 30 minutes, and so does a chat when the model service says how long to wait.
- **More of the app is in Arabic.** Choose the language on the sign-in screen or in Settings, Appearance. Sign-in, the card that asks for your approval, the chat's main buttons and the usual error messages are now in Arabic.
- **Costs are clearer.** Replies from Codex, OpenCode and the other agents show what they cost when the model's price is known, and Usage says why a call has no price. The total under the message box and the one in Usage now agree.
- **Mac menus.** Edit has Undo and Redo, Cmd+comma opens Settings, and View has Reload. A file you drop on the window keeps its own path. The tab items that did nothing are gone. About opens at once in Settings: before, it could hold the window for minutes while macOS looked for the icon. Help has Copy diagnostics in place of an item that did nothing.
- **Security: the office tools stay in your project folder.** A file name that started with a bracket skipped the check that keeps their output inside the folder. Every file name is checked now, and a file called "[Draft] plan.xlsx" is found as it should be.
- **Smaller fixes.**
  - The sheet preview never cuts a number. Before, a narrow column could show "1,261,…".
  - Excel shows the axes of every chart meshpool makes. Links in Word documents are real links.
  - The arrow keys move through the chat list, and Ctrl+/ (Cmd+/ on a Mac) lists the shortcuts.
  - A question from meshpool no longer has "Could not show this item." under it.
  - Settings fits small windows: tabs wrap, dropdowns stay inside the page, the license text wraps, and pages show a placeholder while they load.
  - The spending limit per task goes up to $10,000. "0,5" now means 50 cents, and an amount with more than two decimals is refused.
  - "Asks before changes" is now called "Asks before risky steps", because files in the chat's folder were always written without a question. What it asks about has not changed.
  - Reloading the window stays in the chat you were reading.
  - While meshpool waits for you to sign in, you can open the page again, copy its link or cancel. Before, closing the page by mistake left the button switched off for ten minutes. When you are done, meshpool comes back to the front.
  - Pressing Sign in always asks meshpool's sign-in service again. Before, a "not switched on yet" from earlier was kept for 15 minutes.
  - The card that asks for your approval always names a deletion first, also when the same command uses the internet.
  - A message typed while the app is still starting is kept and sent. On a slow computer it could disappear.
  - A chat or page you open while the app is still starting stays open. Before, a new chat could take its place.
  - On Windows, Stop now ends everything a command started, and so does closing the app. Before, a program could run on by itself.
  - On Windows, a file you open from meshpool in PowerPoint, Excel or Word stays open when you close meshpool. Before, closing meshpool could close that program too.
  - Many open chats take less memory: they share the tool lists they all use.
  - The preview of a file that has been open for hours no longer fails now and then.
  - Tall windows such as New task fit a small screen, with their buttons in view.
  - The Artifacts page names the chat a file came from, and its tiles wrap in a narrow window.
  - The Plugins page has one name everywhere, and the sidebar lights the page you are on.
  - Send now no longer stays lit over an empty message box after you add to a running task.
  - The Plugins page scrolls as it should. Its search and tabs stay in view, a tab opens at its top, Page Down works at once, and turning a skill on or off keeps your place.

**Known issues**
- Arabic is a draft: a native speaker has not reviewed it yet. The text inside most pages, windows and settings is still in English.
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
