# Faults found by the technical tests

Worst first. Found on 07d36e7c6 (0.0.54) unless it says otherwise. "Repeat" is a command to run from the repository, with DIR as the app folder; every app start goes through `testkit/heavy.sh`. Numbers in brackets after a file are its lines at 07d36e7c6.

## Lost work

### 1. Undo leaves a dead link where the person's file was
- **What a person sees.** The agent moved a file and put a link in its place (`mv a.csv data/a.csv; ln -s data/a.csv a.csv`). Undo says "Kept as it is: a.csv. It is a link, so Undo left it as is", but it removes the moved file, because the turn had made it. `a.csv` no longer opens, and its content is nowhere in the folder. A copy lies only in the app's data folder (the message says that a copy was kept, not that the file is gone).
- **Repeat.** `python testkit/technical.py undo --app DIR --only "link where" --scale 0.05 --seed 11`. In the mixed run with seed 11 it is 3 of 3 times that a link was made.
- **Cause.** `checkpoints.py` (1430-1450, in `revert_to_before`): the current value `!link` counts as "can't tell what it holds now", so the path is kept, while the file the link points to is deleted as one the turn made. The file from before the turn is stored and could be put back: the turn itself recorded the link as its own change. The code that replaces a link by a file is there (`if p.is_symlink(): p.unlink()`) and is never reached.
- **How often.** Rare in finance work, more likely in code projects.
