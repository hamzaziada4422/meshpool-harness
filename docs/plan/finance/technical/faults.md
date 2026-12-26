# Faults found by the technical tests

Worst first. Found on 07d36e7c6 (0.0.54) unless it says otherwise. "Repeat" is a command to run from the repository, with DIR as the app folder; every app start goes through `testkit/heavy.sh`. Numbers in brackets after a file are its lines at 07d36e7c6.

## Lost work

### 1. Undo leaves a dead link where the person's file was
- **What a person sees.** The agent moved a file and put a link in its place (`mv a.csv data/a.csv; ln -s data/a.csv a.csv`). Undo says "Kept as it is: a.csv. It is a link, so Undo left it as is", but it removes the moved file, because the turn had made it. `a.csv` no longer opens, and its content is nowhere in the folder. A copy lies only in the app's data folder (the message says that a copy was kept, not that the file is gone).
- **Repeat.** `python testkit/technical.py undo --app DIR --only "link where" --scale 0.05 --seed 11`. In the mixed run with seed 11 it is 3 of 3 times that a link was made.
- **Cause.** `checkpoints.py` (1430-1450, in `revert_to_before`): the current value `!link` counts as "can't tell what it holds now", so the path is kept, while the file the link points to is deleted as one the turn made. The file from before the turn is stored and could be put back: the turn itself recorded the link as its own change. The code that replaces a link by a file is there (`if p.is_symlink(): p.unlink()`) and is never reached.
- **How often.** Rare in finance work, more likely in code projects.

### 2. Undo misses a change that keeps the file's length and its time stamp, and says nothing
- **What a person sees.** A command changes a file and puts its old time stamp back, and the file is as long as before. After Undo the changed file is still there. The message names neither the file nor a reason ("Kept as it is" lists only files it knows about), so the person believes that all is as before.
- **Repeat.** `python testkit/technical.py undo --app DIR --only "new time stamp" --scale 0.05 --seed 26`. In the run of 303 changes with seed 26 it happened in 7 rounds.
- **Cause.** `checkpoints.py` (816, 874, and 407): a file counts as unchanged when length and time stamp are the same as in the cache. The time of the last change of the entry (`st_ctime_ns`), which a program can't set back on Linux and macOS, is not looked at.
- **How often.** Rare: `cp -p`, `rsync -a`, `touch -r` or a script with `os.utime`, together with an equal length (a figure replaced by one with as many digits in a CSV or a fixed-width file).

## Scrolling (gate 13)

### 3. A page opened right after a chat is thrown to its end (WebKit)
- **What a person sees.** They click a chat and at once Plugins or Memory, and the page stands at its last line.
- **Measured** in WebKit, window 1440x560, the moment picked by a script: Plugins 954 px and Memory 1,740 px when opened 0 or 1 frame after the chat is drawn; with the side panel open also after 2 frames (Plugins). On finance/w-G1 at b6c722cd0: 0 px in all twelve cases. How often a hand hits the moment isn't measured; on a slow computer it lasts longer.
- **Repeat.** `ENGINE=webkit ONLY="a page right after" SIZE=1440x560 node testkit/scroll_rows.js APP_PORT MODEL_PORT SETUP OUT`, or `python testkit/technical.py scrolling --app DIR --only "webkit.*rows"`.
- **Cause.** `ui/app.js:1505`: two frames after a chat is drawn `scrollConv()` runs without a check that the chat is still open. And `readerAnchor()` (`ui/app.js:3153-3177`) writes the old position for 45 frames after the side panel or a preview comes or goes, also when another page has taken the box.
