# Finance run: where it stands

26 December 2026. This is not finished: no gate has passed as a whole, nothing is in `main`, and no release should be made from it. The finished part is on `finance/integration`, a draft pull request.

## 1. What a finance user can do now that failed before

These hold on `finance/integration`, not in the released app.

- Ask for a deck and get one written the way Claude Cowork does it: the model writes it, looks at every page, mends once and stops. A new deck takes about 4 requests to the model; the slides engine took about 40 more.
- Send last month's deck and get this month's in the same look. Before, it was redrawn in ours.
- Go on in the same chat: "it" means the deck just made, not the one sent first.
- Get an Arabic page whose tables, bullets and charts read from the right, in PowerPoint and in our preview and PDF.
- Work without false messages in the test cases, such as "fix the project code" for a slide script.
- Have a model's logic checked, such as a case that says rents fall 30% while revenue doesn't move. 11 of the 12 planted faults are caught now, 3 before.
- Read further up while a reply is written, without being thrown to the end. A window that loads again comes back to the line being read.
- See when a reply says "done" and nothing was done. The app sends it back once, and says so below the reply if nothing changed.
- Get the model's full thinking. Until 26 December the app gave thinking and answer together 8,192 tokens, an eighth of what the maker gives, dropped the thinking after every step, and never sent the setting "High". Now there are 64,000, the thinking is kept from step to step, and the menu does what it says.
- Get a page with words printed over a table caught and mended. Until 26 December the app let it out, and when the model did mend it, put the broken page back.
- Find fewer old faults on the screen, such as a cost shown three times, two side panels with the same content, or buttons above a file card (`ux/old_faults.md`).

## 2. Gates

| Gate | At the start | Now | Evidence |
|---|---|---|---|
| 1. Planted model faults, 11 of 12 and 36 of 40 | 3 of 12 | first half reached: 11 of 12, nothing said about the good model. Second half not: 4 of 40 on `finance/w-D1` | `testkit/planted_faults.py`, `board.md` |
| 2. Ways to give a limit, 95% | 13 of 32 lengths, 2 of 11 decisions | not passed: the work on `finance/w-B1` isn't joined | `board.md` |
| 3. Bad models, 65 of 69, and 110 requests | 104 of 144 | reached on a65938722, to be repeated on the last version: 137 of 144 (95.1%) end right or honest, and the bar is 65 of 69 (94.2%). All 110 ordinary requests go through | `testkit/bad_models.py` |
| 4. Twelve exam cases | none run | none run; the exam is still sealed | |
| 5. Five live cases | none | none, no paid call was allowed | |
| 6. Ten desktop tasks, 8 of 10 | not run | not run | |
| 7. Full suite, lint and journeys | passed on the released version | not passed yet. On 95233d7b7: 1,210 files, 23,083 tests passed, 41 skipped, 2 failed. Both tests expected the old small room for thinking and are rewritten; the run on the last version isn't finished. Lint passes. The journeys passed on 9dd83f125 but for overlap (358 of 370; the affected ones pass since) and must be repeated. An earlier version of this report said that the suite and lint passed on 9dd83f125. That was incomplete: 8 files had been left out, one test failed, and the stricter lint of the pull request found 12 errors | `finance/integration` |
| 8. Fewer rules than 795, 50 and 2,625 | 795, 63, 2,611 by our counter | not passed: 793, 56, 2,741 | `testkit/rule_count.py` |
| 9. Nothing private | | nothing found, but no private file was ever attached, so the list of private words is empty | |
| 10. At most 19.50 USD | | 0 spent through the guard | |
| 11. 24 users | | not passed: 6 users on the old version, files 7.75 of 10 on average | `board.md` |
| 12. Technical programme | | not passed: only parts were run | `technical/` |
| 13. Scrolling | thrown up to 1,740 px | reached on 9dd83f125, to be repeated on the last version: all 498 checks pass in Chromium and all 498 in Safari's engine | `technical/` |

## 3. The exam

The sealed exam was not opened. In five practice cases, the same model worked once in our app and once with plain open-source tools, and a judge who didn't know which was which gave marks out of 10.

| | Before: app, plain tools | After: app, plain tools |
|---|---|---|
| Larger stand-in model | 7.2, 8.4 | 8.4, 8.5 |
| Smaller stand-in model | 6.0, 6.6 | 6.5, 6.2 |

About level, not ahead. One pair can swing by a point. These marks are older than the newest slides work, which was judged only by the person who built it. The commonest reason for losing was our own refusals, checks and slides engine getting in the way. The monthly slides are still lost with the smaller model.

## 4. Which model does which job, cost and time

The default stays DeepSeek V4.1 Flash. On `finance/w-join` it also writes and looks at its own files, and another model reads a file only when the author never looked. What a full case costs and takes with it wasn't measured. In public tests it solves 42 to 47% of spreadsheet tasks, and the best models 65 to 70% at 25 times the cost or more. No change of ours closes that gap; choosing a stronger model for finance work would. That is the owner's decision.

## 5. What is still worse than Claude or ChatGPT

- The default model is weaker, and the model matters more than the program around it.
- Cowork runs scripts in a virtual machine that sees only the chosen folder. Ours run on the computer, and in "Full access" they can write outside the folder without asking.
- About 100 kinds of messages from the app still go to the model during work. Only the wrong ones we met are gone.
- With two chats in one folder, Undo can leave files in place. Nothing is lost, but it isn't complete.
- A question to the person waits 5 minutes, then the step is skipped and the job goes on.
- Smaller faults of the desktop app are open (`ux/old_faults.md`), such as no email or "Sign out" in Settings.
- When the model quietly changes something nobody asked for, or misquotes a document, the reply doesn't say so. The list of changes shows the first.
- A figure in the reply that the named file doesn't hold is sent back once and then said. About a quarter of made-up sums still pass by chance.
- The gateway caps a reply at 16,384 tokens (November 2026, `app/profiles/notes.md`), a quarter of the room the app now asks for. Only its owner can raise that.

## 6. What was not tested

- The default model. All requests were answered by hand or by stand-in models, so the tests show that the app does its part, not how good the default model's work is. Whether the added thinking makes its content better is expected and not measured.
- Real Windows and Mac computers, and real PowerPoint, Excel and Word.
- The exam, the desktop tasks, and 18 of the 24 users.

## 7. Money

0 USD through the guard. The gateway's own figure was not read.

## 8. Publishing

There is no command to give yet, because the release isn't prepared. It should follow only after the gates pass.
