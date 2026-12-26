# Faults found by the technical tests

Worst first. Found on 07d36e7c6 (0.0.54) unless it says otherwise. "Repeat" is a command to run from the repository, with DIR as the app folder; every app start goes through `testkit/heavy.sh`. Numbers in brackets after a file are its lines at 07d36e7c6.

## Lost work

### 1. Undo leaves a dead link where the person's file was
- **What a person sees.** The agent moved a file and put a link in its place (`mv a.csv data/a.csv; ln -s data/a.csv a.csv`). Undo says "Kept as it is: a.csv. It is a link, so Undo left it as is", but it removes the moved file, because the turn had made it. `a.csv` no longer opens, and its content is nowhere in the folder. A copy lies only in the app's data folder (the message says that a copy was kept, not that the file is gone).
- **Repeat.** `python testkit/technical.py undo --app DIR --only "link where" --scale 0.05 --seed 11`. 0 of 17 such changes came back.
- **Cause.** `checkpoints.py` (1430-1450, in `revert_to_before`): the current value `!link` counts as "can't tell what it holds now", so the path is kept, while the file the link points to is deleted as one the turn made. The file from before the turn is stored and could be put back: the turn itself recorded the link as its own change. The code that replaces a link by a file is there (`if p.is_symlink(): p.unlink()`) and is never reached.
- **How often.** Rare in finance work, more likely in code projects.

### 2. Undo misses a change that keeps the file's length and its time stamp, and says nothing
- **What a person sees.** A command changes a file and puts its old time stamp back, and the file is as long as before. After Undo the changed file is still there. The message names neither the file nor a reason ("Kept as it is" lists only files it knows about), so the person believes that all is as before.
- **Repeat.** `python testkit/technical.py undo --app DIR --only "new time stamp" --scale 0.05 --seed 26`. 2 of 18 such changes came back; in the mixed run of 303 changes with seed 26 it happened in 7 rounds.
- **Cause.** `checkpoints.py` (816, 874, and 407): a file counts as unchanged when length and time stamp are the same as in the cache. The time of the last change of the entry (`st_ctime_ns`), which a program can't set back on Linux and macOS, is not looked at.
- **How often.** Rare: `cp -p`, `rsync -a`, `touch -r` or a script with `os.utime`, together with an equal length (a figure replaced by one with as many digits in a CSV or a fixed-width file).

### 2b. After an hour Undo no longer has the person's version
- **What a person sees.** They work in a chat, close meshpool, open it later, let the chat change or delete files, press Undo, and for some files it says "its earlier copy is missing or damaged, so it was left as is". A deleted file stays gone. Found by R11.
- **Measured** on 5923e856f (finance/w-A3), an hour later, seed 26: 5 of the person's files in one chat. 07d36e7c6 with the same seed and changes: every file came back, so the fault is the branch's own.
- **Repeat.** `python testkit/technical.py undolater --app DIR --only "an hour" --seed 26`.
- **Cause** (read in the code of 5923e856f). `checkpoints.py:885` and `:967` write four parts for a file in the list of unchanged files; `_marks()` at `:1906` still looks for three, so `gc()` deletes every copy that only this list names, once it is an hour old.

## Scrolling (gate 13)

Measured is the line being read: its place on the screen before and after. "Repeat" means `node testkit/scroll_rows.js APP_PORT MODEL_PORT SETUP OUT` with ONLY and EVENT set, on an app that `testkit/tech/scrolling.py` filled, or `python testkit/technical.py scrolling --app DIR`.

### 3. A page opened right after a chat is thrown to its end
- **What a person sees.** They click a chat and at once Plugins or Memory, and the page stands at its last line.
- **Measured** on 07d36e7c6, the moment picked by a script. 1440x560: Plugins 954 px and Memory 1,740 px in WebKit, 959 and 1,747 px in Chromium. 1440x900, Chromium: 6 of 12 cases thrown, all with the side panel open. finance/w-G1 at b6c722cd0: 0 px in every case, both engines. How often a hand hits the moment isn't measured; on a slow computer it lasts longer.
- **Repeat.** ONLY="a page right after".
- **Cause.** `ui/app.js:1505`: two frames after a chat is drawn `scrollConv()` runs without a check that the chat is still open. And `readerAnchor()` (`ui/app.js:3153-3177`) writes the old position for 45 frames after the side panel or a preview comes or goes, also when another page has taken the box.

### 4. A picture that arrives late moves the text being read
- **What a person sees.** They open a chat, scroll up a little and read; the picture above, in the same message, comes in and the line is gone from the screen.
- **Measured** on 07d36e7c6, Chromium, 1440x900, picture 2.5 s late: 509 px.
- **Repeat.** ONLY=reading EVENT=picture.
- **Cause.** `steadyHistory()` (`ui/app.js:2204`) corrects only for whole messages that lie above the view, not for what grows inside the message being read.

### 5. The end of a long reply moves the text up by 33 px
- **What a person sees.** They read further up in a reply while it is written; when it ends, every line jumps up by one row. Found by U0, who saw it in 5 of 5 turns.
- **Measured** on 07d36e7c6, 1440x900: 33 px, one jump, in Chromium and in WebKit. finance/w-G1 at b6c722cd0: 0 px in both.
- **Repeat.** ONLY=reading EVENT="to its end".
- **Cause.** `setWorking(null)` (`ui/app.js:1967`) removes the line "Writing the answer" at the top of the reply; `steadyHistory()` makes up for messages that change their height, not for one that goes.

### 6. A memo made again starts at its top
- **What a person sees.** They read page 2 of a memo in the preview, ask for a change, and the preview is back at the top.
- **Measured** on 07d36e7c6, Chromium: 146 px -> 0. Deck and workbook stay.
- **Repeat.** ONLY="a preview made" EVENT=memo.
- **Cause.** `pvRefresh` (`ui/preview.js`) sets the old position before the new pages have their height.

### 7. A chat comes back at its end when the app is opened again
- **What a person sees.** They were half way up a long chat, close meshpool, open it, and the chat stands at its last message.
- **Measured** on 07d36e7c6 and on finance/w-G1 at 3985a9239, Chromium: about 14,000 px away.
- **Repeat.** ONLY=leaving.
- **Cause.** The places are kept in memory only (`PLACE`, `ui/app.js:1395-1450`).

### 8. Opening a preview moves the line being read
- **Measured** on 07d36e7c6, Chromium: 49.5 px, other lines up to 198 px. finance/w-G1 at 3985a9239: 0 px.
- **Repeat.** ONLY=leaving.
- **Cause.** `readerAnchor()` holds the message, not the line in it; `paneAnchor()` (`ui/app.js:3294`) would hold the line.

### 9. The keys don't scroll
- **What a person sees.** In a chat that was just opened, Page Up and Page Down do nothing while the cursor is in the message box; in a preview Page Up, Space, the arrows and End do nothing; in Settings nothing moves while the cursor is in its search.
- **Measured** on 07d36e7c6, Chromium.
- **Repeat.** ONLY=keyboard.

### 10. At the end of a chat a card gives a small jump back
- **Measured** on 07d36e7c6, Chromium: a question 3 px three times, an approval 33 px once. finance/w-G1 at 3985a9239: the same, and a file card twice, up to 66 px; at b6c722cd0 a file card 29 px once, question 4 px, approval 33 px.
- **Repeat.** ONLY="at the end".
