# The meshpool system: the work log

Values are in `system.css`, icons in `icons.html`, every part in every state on the Parts boards. To draw a new screen: `from lib import *` in `/tmp/mp-look/tmp/system/` (`frame`, `msgbox`, `note`, `filecard`, `place`, `plate`, `board`), then `run.sh NAME`, which draws it and checks sizes, contrast, edges and cut words.

**The idea.** Days are headings, work is a log. The narrow margin at the start says when and in what state. The wide column says what. The person's own files are the only pictures.

**Fonts.** Archivo 400, 500, 600 for everything. `.display` (Archivo 600, a little wider) only for page titles, day numbers and the question on a permission card. Noto Kufi Arabic for Arabic, IBM Plex Mono for code only. Figures always line up.

**Type steps.** 13 notes and keys, 14 second lines, 15 the interface, 17 what was asked and answered and row titles, 20 chat title and the Home box, 28 page title, day number and the big question, 40 first run only. Nothing under 13. What was asked is 500 on a light tint that runs the full column, the answer is 400 on the page: in a long chat the tints are what the eye finds.

**Space steps.** 4, 8, 12, 16, 24, 32. Page edge 32, 28 in a chat beside a file. Margin column 120, or 62 when a file is open beside the chat. Controls are 36 high, 40 on a permission card, never under 24.

**Blue.** One filled blue button on a screen: the next thing to do. When text is ready to send, Send takes the blue and the others go plain. Blue words are links or "Running". Amber is "Waiting for you", red is "Did not finish" or a harmful step, always with the words or a shape of its own.

**Chosen.** Two looks only. Dark fill: one of a set (the day, the tab). Raised: where you are (the chat in the list, Chat or Code). Grey in a menu is only the row pointed at; the choice there has a tick.

**Card or rule.** A list gets thin rules. A new day gets a dark rule. A card is only for something you hold or answer: a file, the message box, a question, a menu. No card in a card. Pages have square corners, tools 6, cards 10.

**Depth.** Frame, page, raised. In light the raised level has a shadow; in dark each level is lighter than the one below it, the chosen chat also has an edge, and only menus have a shadow. Page pictures are dimmed to 93% in dark.

**State.** The line in the top bar is on every page and opens the list; with nothing to say it is not there. On Home: state, reason, one button at the end of the row. In the list of chats the state takes the place of the file icon: two bars, a ring, a ring with a mark, each read aloud in words. After a failure: "Your file is unchanged", when that is true. Before a risky step: "Nothing has been sent".

**Risky questions.** Who, from which address, the words, every page. "All inside Harlow & Reed", or how many are outside and who, in amber. The safe answer has the focus and Esc. The line under the buttons says what the middle choice does. After "Send to me first" the question stays, with a line of proof above it. After "Do not send" the email is kept in the chat, and the counts change at once. The last word in a harmful question is red with an edge, and stands apart.

**Files.** Every finished file has its card in the answer that made it: page, name with its ending, kind, pages, version, and in words where it is saved. The folder is a button that shows it there. The card has the main button when the file is not open beside the chat. The pane says the same place under the name. Several files in one folder share one line. "Undo" always names what: "Undo version 2".

**Pictures of files** sit on one grid in equal boxes, the top of the page in each: 4 on Home, 5 on Files, 3 in a narrow window. The tick is on the second line, never on the picture. A day that shows fewer files than it has says so and offers the rest. The list has kind, folder, the chat that made the file, and the time.

**Money and model.** One line under each question is its receipt: which model read which files, how long, what it cost. Opened, it lists the steps. The name in the message box is only for the next message. The chat total is in the chat header, today's total under the box on Home and in the menu under the name.

**Where data goes.** The line under every message box says that text and the files it reads leave the computer, with a link. The link opens a card: what stays, what is sent, who gets it (from the provider setting, never typed in). Country, time kept and training are answered on the page it links to, and only once they are confirmed (`docs/DATA.md`).

**One search.** The box in the top bar (Ctrl K) finds files and chats, by name and by words inside. There is no other search in the frame. On Files it opens on the Files tab. Each version of a file is its own result, with its day. Find in this chat (Ctrl F) opens in the chat header.

**The week and the list.** Pinned projects and chats first, then days, newest first, the same on every page. Choosing a day takes the list there, and Home and Files too; "Today" brings all back. Opening an older chat does the same, so the week always shows the day of what is open. Dark fill is the day shown, an edge is today, a dot is a day with work, read aloud as "Tuesday 22 December, 15 files". The week is one Tab stop with arrow keys; it starts on Monday or Sunday by region.

**Coming up** shows scheduled tasks and events of a connected calendar, and names that calendar. A click writes the request in the box; nothing starts until it is sent. With no dates the row is gone.

**What moves.** Colour on hover and press 120 ms. Menus 160 ms, from the button. File pane and side column 200 ms. Steps fold in 200 ms when an answer is done. A new entry fades in once. Nothing loops but the small ring beside work that is running. With reduced motion nothing moves.

**Right to left.** Only start and end, never left and right. The frame, the margin, progress and `next`, `back`, `undo` arrows turn round (`flip`); send, code and page pictures do not. Latin names, amounts and file names sit in `<bdi lang="en">`, at 500 beside Arabic text. An Arabic file name on an English page keeps its ending on the right (`fn`). Second lines are 15 in Arabic. Figures are 0 to 9 everywhere, as in the files. Day names are written out, so the side column is 288.

**Narrow and 200% text.** 200% zoom at 1440 wide is laid out as 720 by 450, so narrow and large text are one design. Under 1100 the side column and pages open from a menu button, and an open file covers the chat with "Chat" as the way back. Under 900 the margin becomes a line above each entry, tabs become one menu, and Search becomes an icon. In a low window at most one bar stays above and one below. The state line stays, except over an open file. Words wrap, never cut.

**Reach.** Focus is a 2 px ring, 2 px away. "Skip to the page" is the first Tab stop. An icon alone shows its name on hover and on focus. Bars take their own room and never lie over the list, so the focused row is always in view. The grid of files is one Tab stop with arrow keys, Space ticks. Mark a change: Up and Down go from part to part, Enter takes one, Esc stops. The edge of the file moves with the arrow keys. The page keeps the size last chosen; "Text only" is one of the sizes. Nothing appears only on hover.
