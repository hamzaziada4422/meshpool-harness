# Documents and decks session

Session: https://claude.ai/code/session_01Pf4xaPWKHkrJKRX7FEi2Mv, branch `swarm/cloud-docs`. If the container restarts: do the setup in `README.md` with the notes below, then go on with the first item that is not merged.

| Item | State | Commit |
|---|---|---|
| EXCEL | second run: two findings of the last review left (`open-EXCEL.json`) | |
| WORD | being fixed | |
| STORY | being fixed | |
| LIBRARY | being fixed | |
| MASTERS | waiting | |
| O3 | waiting | |
| DK11 | waiting | |
| FILECHECK | waiting: after WORD and EXCEL | |

## Setup notes

- The ECMA site resets connections from here, so `--install-schemas` fails. The same schemas are in the repository: `cp app/engines/office_kits/deck/third_party/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/*.xsd app/engines/forge/schemas/ooxml/`.
- `testkit/swarm_env.sh` cuts the proxy, so `git push` fails in a shell that has sourced it. Push, and run `item merge`, in a clean shell.
- The browser here is Chromium 1243: `~/.mp-swarm/bin/pip install playwright==1.63.0`, or the browser tests skip. This is for the test environment only; the app stays on 1.65.2.
- `item new` makes a new branch when there is no local one: first `git branch swarm/ID origin/swarm/ID`.
- One workflow per item: `documents-item.js`, with `args: {base, session, item: {id, n, owner, task, deck, known, fixed, open, extra}}`. `open` = findings of a review that still have to be fixed: the run starts there.
- Item branches are pushed only by being merged into `swarm/cloud-docs`. The copies on GitHub are the first session's.

## Decisions

- 20:35 FILECHECK is a new item from `../bar.md`: a finished Word file, PDF, workbook or deck is checked against the request (numbers, titles, what had to stay unchanged) by the app, whatever the model, and repaired or reported in one plain sentence. The lead's CORRECT owns `core.py`, so this item brings the check of the file itself and a small hook.
- Later items also get `bar.md` in their task (`extra`), and their rows in `../parity.md` are filled in when they merge.
- 20:36 FILECHECK, agreed with the lead: CORRECT checks the reply text (`agent/rightcheck.py`, `evidence.py`, `honesty.py`, `rightsteps.py`, `saidnum.py`: leave alone), FILECHECK checks the finished file against the request. Own module, one call inside `_check_figures(root, since, cp, given)` in `agent/core.py`, rows with kind `file_check`, one short sentence each. `given` comes with CORRECT (branch `swarm/CORRECT`), so start after it is merged. The app repairs what it can by itself, lets the model try once, checks again (today `figures_checked` stops that), and adds the plain sentence itself if something is still missing. No finding when the request can be read in more than one way. No new setting.
- 21:50 EXCEL: four review rounds left two wrong-number cases, so it runs once more from `open-EXCEL.json`. Where a list ends is now decided by its structure (what the total adds up), not by a list of words.
- 21:50 FILECHECK compares the files themselves before and after the turn, whichever tool wrote them: a lean Work chat has no write tools and writes through the shell (see `../found.md`).
- `../parity.md` exists: rows that name an item of this session are updated when that item merges.
