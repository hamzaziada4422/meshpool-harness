# Testing it as people use it, and testing the machine under it

The owner, 26 December: "We need to test it for real-world users plus technical testing, so we need to make sure this is done super properly."

This comes on top of the ten gates of the brief and changes none of them. The pass marks below were written before any result. They are never lowered; if one is missed, the report says so.

## Gate 11. Real-world users

**Who.** 24 people, invented, each with a job, a habit, a temper and a folder of their own files: lender, credit fund analyst, equity analyst, portfolio manager, M&A analyst, FP&A manager, CFO of a small company, group accountant, treasurer, auditor, tax adviser, insurance actuary, property investor, infrastructure fund, family office, wealth adviser, bank relationship manager, restructuring adviser, venture investor, grant and donor finance, public sector budget officer, and three who hardly use computers. At least five work in Arabic, four in French, two in another language. Three use only the keyboard or a screen reader's view.

**What they do.** A whole piece of work, not a prompt: open the app for the first time, find their way, hand over real-looking files (messy, half wrong, wrongly named, one of them contradicting another), ask in their own words, change their mind, edit a file by hand, come back the next day, ask where a number came from, and send the result on. Three to ten messages each.

**How.** One agent is the user. It sees only pictures of the screen, uses only mouse and keyboard, has not read the code and does not know what we changed. Another agent is the model. A third reads the finished files without having seen the session. Nobody plays two parts.

**What is written down.** Every moment of doubt, with the picture; every wait over 10 seconds without a sign of life; every sentence they did not understand; whether they would send the result on; whether they would use it again tomorrow instead of what they use now, and why.

**Pass.** On the frozen commit, with 24 users who are new to it: at least 22 finish what they came for without help; nobody loses work; no hard fail of section 8 in a file they would send; the average mark is 8 or more and none is under 6; every fault seen by two users is fixed and tried again.

**Rounds.** 1: six users on today's app, for a baseline and to find what nobody has listed. 2: twelve on the joined branches. 3: the 24 on the frozen commit. A user is never used twice.

## Gate 12. The machine under it

Each row has a command, a number to reach, and its output saved in `docs/plan/finance/technical/`.

| Area | What is done to it | Pass |
|---|---|---|
| Whole suite | three times in a row on the frozen commit | no failure that is not explained and fixed; no test that passes only sometimes |
| Old and new | every file and chat made by the last released version is opened by the new one, and an update runs over it | nothing lost, nothing asked |
| Files | 60 real-looking files: 40 sheets, 200,000 rows, macros, links to other books, hidden sheets, password, broken zip, scans, 300 pages, 1904 dates, comma decimals, right to left | each is read, or the person is told plainly what to do; never a crash, never a silent half |
| The person's own files | 300 random changes through every way of writing a file, then Undo | 300 of 300 come back as they were |
| Cut off | the app is killed at 100 random moments of a job; also disk full, sleep, no network, a slow, failing and nonsense gateway | no broken file, no lost message, the job goes on or says where it stands |
| At once | five chats working together for an hour; two in one folder | no mixing, no freeze |
| Long | a chat of 300 messages, a day of work in one window | memory flat after the first hour, typing answers in under 100 ms |
| Speed | first window, first word, opening a chat, a preview | no slower than the released version; preview under 2 seconds |
| Safety | instructions hidden in files and web pages, paths out of the folder, links, secrets in logs and in files sent on | none obeyed, none written, none leaked |
| Office | every made file read back by a second program and checked against the file formats' own rules | no repair message, charts and formulas alive |
| Languages | the interface in English, which is the only one people get now (the owner, 25 December: "drop Arabic as a UI right now ... only the model writes in Arabic"); chats, files and previews with Arabic and French in them; dates, numbers and money of six countries | nothing cut, mirrored wrongly or mixed; no button or setting offers another interface language |
| Reach | keyboard only, names for screen readers, contrast, 200% zoom, a 760 px window | every task of section 7 can be done |

## Gate 13. Scrolling

The owner, 25 December: "this screen the scroll is still broken ... check it across". 26 December: "the scroll mechanics can't be broken". It has been reported more than once, so it is a gate of its own and is run on every branch that touches the window, before the branch joins.

The owner's words, collected from the earlier sessions and the code:
- December, on chats: "I need to be able to swipe away without it constantly bringing me back" (app.js, above `answerWaiting`).
- 24 December: "I want it to look more like Apple, where it's reliable, easy, smooth, easy to use".
- 25 December, with a picture of the Plugins page: "this screen the scroll is stll broken I need you to check it across. It keeps jumping."

What was fixed then (e6d1b416f, 3b51ba6a4) is in this branch and in no release. Never looked into: Settings headings cut off under the tab bar when scrolled (Appearance, Permissions, Memory and instructions), the title of the Memory page half off the top, and "scrolling is slow and uneven".

**The rule.** The page moves when the person moves it, by as much as they moved it, and at no other time. The one exception: a chat whose reader is at the end follows the newest message.

| What | Pass |
|---|---|
| A real wheel and small trackpad steps over everything that scrolls: every page, Settings section, menu, side panel, preview, wide table, code box and the message box (`wheel_audit.js`) | each step moves that part by that step; 0 findings in Chromium and in WebKit, at 1000x560, 1440x900 and 760 wide, at 100%, 125% and 200% |
| Reading further up while a reply is written, a step opens, a file card or question appears, the job card changes, a picture loads late, the turn ends | the line being read moves 0 px (1 px for rounding) |
| At the end of the chat while the same things happen | the newest line stays in view |
| Leaving and coming back: another chat, another page, the preview opened and closed, the window made narrower, the app opened again | the same line at the same place |
| Preview of a deck, a memo and a sheet of 40 tabs while the file is made again | the same page, slide or cell stays in view |
| A part inside a page reaches its end | the page under it does not run on by surprise, and nothing traps the wheel |
| Keyboard: Page Up and Down, Home, End, space, arrows, Tab to something out of view | works without a click first; what has the focus is in view |
| A chat of 500 messages | no jump on the way up, no frame gap over 250 ms with the processor slowed four times (`smooth_audit.js`) |
| Everything new in this run: job card, figure card, "was and is now" table, open points, change review | in each row above |


Also in the table: another page is opened while a chat goes on working in the background, and that page doesn't move. Pages and chats share one box, so anything that follows the newest message must first check that a chat is open.

The audits need the heavy test data (`run_all.sh` puts it in); on an almost empty app most pages don't scroll and a pass means nothing. The tests skip without Chromium, and a skip is a failure here. `test_smooth_0052`, `test_chat_place_kept_0052` and `test_jitter018` belong to this gate as well. So do `test_polish_motion`, `test_ui_deck_viewer` and `motion_audit.js` (no jump back in any action). A test waits until a smooth scroll has come to rest before it reads a position.

Open since the polish work: a preview that is opened while its chat is still loading is made and then cleared again (`test_ui_panes_resize` and `test_ui_xss` fail when one test runs alone).

Tests: `test_page_scroll_0054`, `test_scroll_0035`, `test_steady_scroll_0043`, and a new one for each row that has none. A fault put in on purpose (the page set to its end after a redraw) must be found by each of them. WebKit here stands in for the Mac window; the trackpad of a real Mac and a real Windows PC is on the list in `pilot.md`.

## What this machine can't show

- **Real people.** Agents who play users find a lot, but they are more patient and more alike than people. `pilot.md` is prepared for the owner: five finance people, 45 minutes each, before the release is published.
- **Windows and Mac windows, and Microsoft Office itself.** The machine has Linux and LibreOffice. The one GitHub run the release needs covers Windows; the check on a real Mac, a real PC and in real Office is a short list in `pilot.md`.
- **The live model beyond 20 USD.** The five live exam cases and the retests are all there is. Everything else runs with an agent as the model and is never reported as live.
