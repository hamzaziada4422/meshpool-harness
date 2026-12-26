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
| Languages | every screen in English and Arabic; dates, numbers and money of six countries | nothing cut, mirrored wrongly or mixed |
| Reach | keyboard only, names for screen readers, contrast, 200% zoom, a 760 px window | every task of section 7 can be done |

## What this machine can't show

- **Real people.** Agents who play users find a lot, but they are more patient and more alike than people. `pilot.md` is prepared for the owner: five finance people, 45 minutes each, before the release is published.
- **Windows and Mac windows, and Microsoft Office itself.** The machine has Linux and LibreOffice. The one GitHub run the release needs covers Windows; the check on a real Mac, a real PC and in real Office is a short list in `pilot.md`.
- **The live model beyond 20 USD.** The five live exam cases and the retests are all there is. Everything else runs with an agent as the model and is never reported as live.
