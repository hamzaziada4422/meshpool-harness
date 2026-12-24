# Decisions

- 17:08 UTC. The run is in a cloud container with 4 cores and 15 GB, not on a Mac. `HEAVY_SLOTS` is 2. Workflows on this machine run at most 8 agents at once.
- 17:08. Based on `79e6d1de`, the newest commit of `claude/admiring-wozniak-qnod9a` (73fb768e plus later work). Another session is still pushing there, so it is merged in every two hours.
- 17:08. The container's proxy adds real keys to calls to `llm.meshpool.ai` and `api.deepseek.com`. `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are not set, so no live call is allowed. Every shell sources `testkit/swarm_env.sh`, which blocks them.
- 17:08. No Windows or Mac here. P2 can only check by reading and by faking the platform; the report says so.
- 18:27 merged the other branch into swarm/integration (4 commits, up to b74b7cbe).
- 18:45 the owner changed two things: the run goes on until everything in the brief is done (the 12 hour limit no longer holds), and other issues found on the way are fixed too. The user's experience is the most important thing: when two items compete, the one a user feels more goes first. The rules in section 2 of the brief still hold, and so does "do not merge to main, do not release".
- 18:46 the owner added: accepting edits, understanding the intent whatever the model, and being correct. New items INTENT (with G9), EDITS, REVIEWEDITS and CORRECT. "Accept edits" can mean carrying out a change that is asked for or approving a change that was made; both are covered. Tested with deliberately weak scripted models, as live models are off.
- 19:46 heavy.sh has no order, and jobs waited an hour while newer ones got in. A dispatcher outside the repository now lets waiting jobs in by priority (items near merging first), then by age. The processor is at 97%, so there are still 2 slots.
- 19:59 UX study done; its 14 items go before the new features in the queue. UXALLOW first: rule_for() saves the bare tool exec_command for 'Always allow in this folder', so later commands run without a question. The same code is in the released 0.0.51.
- 20:22 the owner approved extra cloud sessions. Three share the swarm's work (documents, features, platform) and one runs the owner's second brief (look and quality). The split is in handover/README.md. The early wave 2 workflow here was stopped and its branches pushed, because this machine was far too full (load 32 on 4 cores).
- 20:28 the owner set a limit of 10 USD in total for live model calls, for the look and quality session only. Every other session stays at zero. Each call is logged in docs/plan/look/live_calls.jsonl on design/integration, and its runner stops at 9.50.
- 20:28 Claude Design canvases can be created from the cloud sessions (tested). The look session was given an empty one for its three directions.
- 20:30 the owner went to sleep and approved going on without asking. This is read as: every choice inside the two briefs is ours to make. It does not change the briefs' own limits: nothing merged to main, nothing released, 10 USD in total for live calls, safety questions in the app stay, no deleting of the owner's things.
- 20:32 the owner asked that we decide everything ourselves, and that the app be reliable by itself, on par with Claude, and go beyond the brief. The standard is written in bar.md. The platform session gets the misbehaving model tests, the features session the parity table.
- 20:34 FILECHECK (documents session) checks a finished file against the request, CORRECT (lead) checks the reply. FILECHECK hooks into _check_figures in core.py and adds no setting.
- 21:05 misbehaving models: 102 of 144 cases end right or honest on the first run. INTENT, EDITS and CORRECT are measured together against the same test before anything new is written. What is left goes to the platform session (true sentence when the model does not repair, unasked changes, broken-off replies, wrong language). A person's hand edit written over comes first.
- 21:35 look: the lead agrees with the work log (blind panel 7.97, 7.27, 6.70). Before building: "Coming up" shows only real dates, the first day with nothing in it is drawn, the place of a long chat is settled, and the boards are judged again because 7.97 is under 8.5. A screen is rebuilt only after its UX item has merged.
- live money: 1.71 of 10 USD at 21:33. The "before" side stops at 4.00 in total, so the "after" side can be measured.
- 21:42 one hook after every shell step (checkpoints.py and _run_tool, platform session) with two checks: a hand edit written over (platform) and old encodings (features). Files outside the chat's folder that a command names are copied before the step, so Undo can put them back. No new setting, no refused call.
- 21:53 live money: runs paused. The gateway reports input tokens without the tool list for two of three models, so the ledger (1.71 USD at 21:33) may be too low; the lead's estimate is about 3.1. The ledger is corrected upwards and every call is settled with the higher of the reported number and an estimate from the bytes sent. Stops stay at 4.00 and 9.50, on the corrected total.
- faults from the look baseline: refusals 2 and 9 T2A; repeat rule and file names (7, 8) the look session; letters, tables and document rules (1, 3 to 6) the documents session; the deck's growth arrow and doubled facts (10, 11) the deck items here.
- 21:53 live money, corrected: the look session stopped all live calls at 21:52:40 UTC. Counted with the higher of the reported number and 0.55 of the ceiling, all models, the total is about 5.68 USD (recorded: 2.43). This is the high end and replaces the lead's 3.1, which covered one model up to 21:33. "Before" is finished. About 3.80 is left under the 9.50 stop, for one "after" round of asks that have a "before" run, once Q1 to Q3 are merged. The figure is lowered only on the gateway's bill.
- 22:31 B1 and B2, third design. Three reviews broke three versions, each time because words of the request decided which files to hide. Now nothing is taken away on a guess: finished files get cards, files that look like steps on the way are folded into one row with a count, and only more than 10 of those are put away, with a "Put back". What is folded is decided by what happened in the turn, not by words. The word lists go.
- Reviewer calls: when the reviewers find nothing, the main model is not asked again to look at what it made (1 of 6 calls for a small deck change). To the look session, Q3.

## EDITS, second design (23 December, 23:55 UTC)

Three reviews broke the same two parts. The lead decided:
- A whole-file write with a part left out ("... existing rows ...") is put back only where one place is possible; otherwise the file stays as it was and the model is asked for the exact change. The remark is never written into a file.
- A document made again replaces the earlier one of the chat only when most of the text and its opening lines are the same; otherwise both are kept. One click on the card turns either choice round. No word lists.
The rule behind both: a wrong guess may cost a click or one more call, never a line and never a file.

## 24 December, morning: the owner's new direction

- Token use goes down a lot. No workflows, no review rounds, one agent at a time at most, in every session. No new items or bug hunts.
- A new installation starts in Skip permissions (config.py, onboard.py; the owner approved this on the 24th, in place of Bypass). It asks before real destruction (databases, whole folders outside the chat's folder, disks, cloud resources, uncommitted work) and, once for each destination, before something private is sent out. Correction, 15:30 UTC: this line said "asks before deletes"; deleting one file in the chat's folder does not ask, and Undo brings it back. A saved choice and a machine policy still win. The app never writes a message as the person, and a real question goes to the person in every mode, Bypass too.
- Because of that default, INTENT may not go in with its rule that runs a command found in the reply's text (`block_meant`): it would run without a question.
- Look: the work log, the calendar and the icon tiles are dropped. Chat list on the left, chat in the middle, preview beside it, two or three deck examples on the home page, one set of buttons, one icon family, new question cards. The owner sees four frames before anything is built.
- For the release: what is reviewed or fixed and tested goes in, one at a time. Dropped until later: LIBRARY, MASTERS, NEATFILE, STORY2, G4, G5, G6, ENCSHELL, P-long, P-mac, RIGHTCHART, CHARTCRAFT, ASKBANK, and UX items that were not started, except UXSTEPS (the repeated "Thinking" lines the owner's pictures show) and UXCARD (question cards), which follow the new look.
- A deck from an earlier chat could not be revised (77 steps, no file): B6, being built.
- 10:35 full suite on the sixth train (c7d8c49e0): 19,057 passed, 19 failed, 217 skipped. All 19 looked at: real faults repaired (zip preview, misspelt functions in a workbook, an Arabic sentence, a slow style rule), seven expectations changed because the behaviour was changed on purpose. test_memtrim test_start_is_once and one test of test_speech_ui fail now and then.
- Found while landing: chat search left out how a chat ended when only its title matched. Repaired.
- This release: UXPREVIEW, UXREPLY, D2 and B7 when they are close, UXSTEPS (repeated "Thinking"), and the new look with UXCARD after the owner's word. Next release: CORRECT, INTENT (without block_meant), EDITS, REVIEWEDITS, B1B2, D1D3, D5, B5, T3. They are thousands of lines each with open findings, and finishing them costs what the owner asked us to stop spending.
- Limits of the new question in Skip permissions: email and connector sends are not covered, and outside agents ask only for a file that is sent.
- The look session was closed after the owner approved the design; its branch design/integration went in with TRAIN12.
- D1, the clear part of D3 and D4 were small once read, so they went in after all, with fixes of their own and not the large paused branches.
- main (0.0.52) was one squashed commit with the same files as f73ca47e4, so only its history was joined (merge with our files kept).
- First full run of TRAIN12: 20,205 passed, 14 failed. 8 were needless questions about Windows commands in Ask mode (repaired), 3 described the old look, 3 pass alone and fail under load.
- Known risk in this release (ENCSHELL dropped): a shell step can ruin a file in an old Arabic encoding, and Undo does not bring it back outside the chat's folder.

## 24 December, afternoon: usability with test users

- The owner: "the test should be for usability and how good it actually is". Four test users (small models that see the screen and click) used the app with the real model; what they hit is repaired before the merge. Results and marks are in the report.
- A deck already in the folder is a source for a new deck, not a template to write over.
- Recents lists every chat, whatever its folder; a chat already visible under an open pinned folder is not listed twice.
- A memo, a plan or a document is read once by a second reader like a letter, because the first memo held invented facts.
- Nothing about the app's own checks, tools or scratch files is said in the chat. "Kept only the files you asked for" stays in the record and is not drawn.
- On Arabic slides the columns of a table change places in the file itself: PowerPoint's own right-to-left mark is ignored by other programs and by the preview.
- A CSV reaches the deck writer with each figure under its column's name; bare rows made it claim a wrong lowest rent.
- Stopping a change to a deck leaves the deck as it was and hands over no half-made copy.
- The Arabic settings pages are still partly in English. Arabic stays marked a draft.
- The full run of 74c48713e was stopped at 20% because the code had moved on; the final code gets the full run.
- B1 and B2 go into this version after all, in a small form: what a file is kept for is decided by what the reply says, by what another kept file uses, and by its being an archive. When the reply names no file, only the scripts behind an Office file go. This can only take away less than before. The larger design on `swarm/B1B2` (a folded row with "Put back") stays for later.
- A chart that covers filled cells is moved to free columns only in a workbook the chat made in that turn; a workbook the person brought keeps its charts where they are.
- An attached deck, when it is the only one, brings its slides and the slide tools into the message, like a deck built in the chat.
- Chat shows no suggestions of skills or agents by name above the box; the app picks them itself.
- The allowed live spending is used up by its own cautious count, so the last repairs are checked on saved chats and files, not with the model. The cap was not raised.
- Later on the 24th the owner allowed up to 5 USD more for a last live round, so the guard stops at 14.47 by its own cautious count.
- "Make this slide lighter" works on the slide itself, not through a new build.
- The truth check of a deck changes a sentence only when a second reading agrees. Alone it changed a right site code to a wrong one in an Arabic deck.
- Rents and other products of two columns are worked out by the program and given to the writer and the checks as facts, so that a true figure is not sent back as unsourced.
- The owner's word on the 24th, about 17:15 UTC: merge and make the new release once testing is done. The release rule needs GitHub's own test run on the release commit, so Actions minutes are used for that run, for the builds and for nothing else.
- B5, B8 and D5 were complete on their branches and small once read, so they went in. D6, D7, T2 and T3 stay out: their branches are unfinished or conflict.
- An Arabic deck marked 1 of 10 held the release back. What it met is repaired: the chart of an Arabic slide reads from the right, and time charts keep their direction; the order of every column is a fact the writer gets; "the five best" is checked against the table; a figure of the user's own file is not called unsourced; a deck that took more than four and a half minutes is not built a second time for something nobody would see.
- When a table and the request are the only sources, a line that tells something neither says is corrected, still only when the second reader agrees.
- The waiting note in a chat was sent twice and one of the two stayed for ever. It is drawn once and goes when the wait is over. No stage of a deck build is shown, as the owner asked for 0.0.37.
- A chat that starts in a script other than Latin gets one hidden note about the language, so that the first line and the file name are in it too.
- 24 December, 18:00 UTC. The owner had written to each session at 17:19: merge LIBRARY too, review the F2 zip fix, finish the quality branches, run the full suite on the platform branch. "Deal with all of the messages" covers these. LIBRARY is merged. The review of the zip found three faults that would have shipped (a freeze on long text, a file that was only read counted as the chat's own, finished commands counted as running); they are repaired on `swarm/F2FIX` before the release. The quality branches (`design/QUALITY`) go into 0.0.53 too, merged by the session that wrote them, on top of today's code.
- LIBRARY changes only SWOT and 2x2 slides and long processes. The aim of 40% library layouts is not met and was not forced: the engine's own page is kept where it is the better one.
- What a request says about each slide is a contract, in a list or in one sentence and in any language: no extra cover, summary or closing page, and the table or chart it names is on that slide.
- The quality branches, the platform branch and the repaired zip are joined after I read their changes. Where the platform and the desktop had each repaired the same formula check, the platform's version stays, because it finds more.
- The disk filled up during a test run. Only finished temporary test folders and clean, pushed worktrees were removed; every branch is kept.
- The last of the live money went to one memo and the Arabic deck that had failed twice, on the joined code. The cap was not raised, and the app was seen to deliver the deck and say plainly in Arabic that the credit had run out.
- Decks go out in this version although they are the weakest part. The release notes say that a deck takes minutes and must be read before it is sent.
- Full suite on the joined code, 24 December: 54 of 22,162 failed. Three were browser processes under load and passed alone. Two were faults in the product: a chat with a finished deck told the model about the deck but did not list the deck tools after a restart, and a takeaway of one point lost its bold first line when it moved under a table. A minus sign in a previewed table in Arabic was a third, smaller one. All repaired. The rest were wording checks: a scratch copy that is only read says "Read" again, and four tests now look for the same thing where it lives today.
- The 0.0.41 rule on callout sizes is tested on a callout that stands beside its table. Under a short table the takeaway runs across the page at 16 pt, as decided on 22 December.
- Second full run: every test passed, one error in the tests' own clean-up (it joined a thread that was not started yet). Repaired in `app/tests/conftest.py`. The hour-long run was not repeated here for a change to test clean-up alone: the release cannot be published without a full pass on the exact commit anyway.
- 0.0.52 was never published: its test run on main failed on one timing check, repaired since. The 0.0.53 notes say that it is included.
- GitHub tests on Python 3.10 to 3.12 and this run had used 3.13 only, so the full suite also ran here on 3.10 before the merge. The time limit of that job went from 120 to 180 minutes, because the suite grew from 14,097 to 22,163 tests.
- The full suite on Python 3.10: 22,123 passed, 46 skipped, 1 failed. The failure was in the test's own simulation of a locked file, which did not reach Path.unlink on 3.10. Repaired in the test; it asserts the same.
