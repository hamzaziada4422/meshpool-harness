# Documents and decks session

Session: https://claude.ai/code/session_01Pf4xaPWKHkrJKRX7FEi2Mv, branch `swarm/cloud-docs`. If the container restarts: do the setup in `README.md` with the notes below, then go on with the first item that is not merged.

| Item | State | Commit |
|---|---|---|
| EXCEL | merged | `caf04ec59` |
| WORD | merged | `7a8edb159` |
| STORY | merged | `1830585` |
| LIBRARY | parked, reviewed without a blocker, never merged |  |
| DOCRULES | merged | `e2863a996` |
| NEATFILE | parked, built and tested, never reviewed |  |
| MASTERS | parked, three review findings open |  |
| STORY2 | parked, not started |  |
| O3 | parked, not started |  |
| DK11 | parked, not started |  |
| FILECHECK | parked, not started (design below) | |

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
- 21:55 DOCRULES, from the lead and the look session's measurements ("Faults that cost calls today" in `docs/plan/look/baseline/numbers.md` on `design/integration`). Already on `swarm/WORD`, to be confirmed after its merge: table margins in the schema's order (3), "your name" in a sentence (half of 4), growth rates are not added up (5). Left for DOCRULES, failing test first:
  - a letter or a CV is a document (`engines_wanted`, `styled_deliverable` in `office_intent.py`): `make_document` and the house style. Small change: B7 edits the same file.
  - W2 "the answer does not come first" fails a memo that opens with "Harlow & Reed moves to Aldgate on Friday 19 March".
  - `check_workbook` holds a household or office budget to a bank's model rules (X2 for the 0.01 in a check formula, X12 "no master check flag").
  - `make_document` puts a heading "Memorandum" right under the title "Memorandum: Office Move ..." (deepseek-v4.1-flash/move-memo): say it once.
  - After WORD: tables from `make_document` open cleanly (the interim-report run gave up on tables and wrote bullets).
  - Every rule is replayed on documents and workbooks that are right, English and Arabic: a check that is wrong on good work is worse than none. Real faults must still be found.
- 22:05 NEATFILE, from the lead: a new Word or Excel file of this turn is put in order by the app, without a model call, whatever wrote it (models write by hand with python-docx and openpyxl). Runs in `docs/plan/look/live/before` on `design/integration`; I rendered these:
  - `meshpool-max/ar-memo`: wrong. Paragraphs have bidi and jc "right", which means left; both tables lack `bidiVisual`; bullets do not line up. `deepseek-v4.1-flash/ar-memo` has the same jc fault, its table is right.
  - `meshpool-fast/ar-memo`: right already (bidi, no jc). It must come out unchanged.
  - `meshpool-fast/move-budget`: no widths (labels cut off), no header look, no number formats, nothing frozen. The budgets of the two other models are formatted and must keep every choice.
  - Rules: only what is missing; a chosen width, format or style stays; text, values and formulas never change; only files that are new in this turn; on any failure the file stays byte for byte as the model left it.
  - Where: own module, one call at the end of a turn beside `_cache_formula_values` in `agent/core.py`, which already books its rewrite with `cp.own_write` so Undo works. Before the checks, the cards and the preview read the file. Files outside the chat's folder and files a person had before are left alone.
  - Tests: before and after have the same text, values and formulas, the file opens in LibreOffice, and the pages are looked at. Also charts, pictures, macros, merged cells, protected sheets, mixed Arabic and English, and a file the person opened meanwhile.
- 22:55 STORY merged (`1830585`); 486 tests pass on the branch with `swarm/integration` in it. Open points: `done-STORY.json`. STORY2 takes: an Arabic request is never read as a decision, results, an update or a diagnosis (`frame.kind_of` has English words only); "what we sell" makes a company deck a decision (`_DECIDE_VERB`); awareness training for staff is a training deck; a stat worked out with a calc is dropped; the "add this fact id" hint can name the wrong fact; a summary row that loses its bullet leaves an empty band; a small count in the ending asked for ("within 2 minutes") is a fact.
- 22:55 Comparing decks: at 22:23 an agent's run fetched the app's online slide library into `~/.local/share/meshpool/online-library`, and 12 pages of the 12 reference decks changed by it. The baseline was made without it: set `MH_ONLINE_LIBRARY=0` for both sides of a comparison, and look at one render with it, since people have it.
- 23:00 WORD: four rounds, and each found another line glued to the one above it (addresses, signatures, questions between bullets). The default is turned around: lines stay as typed, and are joined only when the whole block is plainly wrapped text. A wrong join changes the document, a line end too many only looks loose. The same test decides about a line after a bullet.
- 23:40 WORD merged (`7a8edb159`), open points in `done-WORD.json`. 617 tests pass with `swarm/integration` merged in. The merge left out one red test, `test_small_bench.py::test_offline_all_lane_budgets_hold`: it is red without WORD too, on `swarm/integration` as well (2,732 tokens in each call, limit 2,410). It broke with `058aede95` (G1: `make_image` in every chat's tools); its parent passes. For G1's owner; the limit was not touched.
- 23:50 EXCEL: the two cases of the second run are solved, one is left: `=C3` in a total row over a TRUE/FALSE or date column becomes `=C3+C4`. The default is turned around as for WORD: a single reference is never made a sum, unless the list has one line, the cell surely holds a plain number and the row is named a total.
- 23:52 STORY2 moves up (the lead): right after EXCEL and DOCRULES. What an Arabic request wants is decided by what is asked, not by a longer word list. The red budget test is fixed by the lead and arrives with the next train.

## Parked on 24 December, 09:30

The weekly limit was reached at night and token use has to come down: no workflows, no parallel agents, one item at a time. The state of the parked work:

- The branches `swarm/LIBRARY`, `swarm/MASTERS` and `swarm/NEATFILE` with these commits exist only in this session's container (the copies on GitHub are older or missing). Each one is saved here as `parked-ID.patch.xz.b64`; I checked that it restores the branch exactly. `git switch -c swarm/ID BASE && base64 -d docs/plan/swarm/handover/parked-ID.patch.xz.b64 | xz -d | git apply --index` (take the file from `swarm/cloud-docs` first). Bases: LIBRARY `c6e50c905`, MASTERS `2ae6fff6a`, NEATFILE `15ccfa53f`. None conflicted with `swarm/cloud-docs` at `e2863a996`.
- LIBRARY: the last review found no blocker; only the merge is missing. A SWOT or 2x2 is drawn on a real layout, normal decks build about twice as fast. The 40% target is far off (2 of 197 slides). `open-LIBRARY.json`.
- MASTERS: Arabic pages are mirrored whole, large templates work. Not to be merged before its three findings are fixed (`open-MASTERS.json`, `blockers`): an English slide after an Arabic one gets Arabic words; "of", "Evidence", "Impact" in English on Arabic pages; a Keynote-size deck attached to a request loses its own closing slide.
- NEATFILE: 39 own tests pass, no review yet. It rewrites people's new files, so review it before it is merged. `open-NEATFILE.json`.
- EXCEL and DOCRULES: their last fixes were checked with the reviewers' own scripts and the tests, not by another full review. Known and left: a wrong total in a table whose row is named in Arabic (الإجمالي) is still not noticed by W7, as before.
