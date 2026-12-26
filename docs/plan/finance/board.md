# Board

Only the lead edits this. States: open, working, review, merged, dropped.

| Item | Owner | State | Test | Commit |
|---|---|---|---|---|
| Cap, brief, appendices B and C | lead | merged | `test_live_run.py`, `planted_faults.py`, `ways_to_ask.py` | first commits |
| Shape of the job sheet and figure book | lead | merged | | `shape.md` |
| A1 outcome and intent | A1, attacked by R2 | fixing, smaller | 18 of 44 honest turns called unfinished (today 0); 45 of 50 undone jobs silent; 13 of 22 edits by hand lost silently; `bad_models.py` 62 (original) and 65 (revised) of 69 | `finance/w-A1` |
| A2 reply and figures held to the files | A2, attacked by R4 | new design | new cases: 52 of 60 wrong replies let through (base 57), 1 of 60 right ones changed; memo and slide lines: 6 of 40 wrong ones missed (base 21), 17 of 40 false alarms (base 15); the word lists go, the reader of the finished work gets the reply too | `finance/w-A2` |
| A3 exact edits, review of edits | A3 | working | | |
| A4 ordinary requests not refused | A4, attacked again by R1 | second version under review | the reviewer's 46 requests: 1 stopped (base 29); his 55 dangerous ones, lost or sent: 8, 2 and 12 in the three modes (base 23, 10, 26), none worse than the base; 18 of the 22 left are files sent out without a question, on the base too | `finance/w-A4` |
| A5 chart claims, page faults | A5, attacked by R4 | built, joins only together with F1 | word lists and claims.py gone; true lines stopped: 0 of 32 new ones, 0 of 559 of its own; false lines caught by code alone 6 of 32, the rest is the reader's and not measured yet | `finance/w-A5` |
| B job sheet | B1, attacked three times by R3 | trial join done: 12 failures | 163 test files: 4,358 passed, 12 failed in 5 files, back with B1 together with three small faults; 45 new prompts by R3, read by others: 0 faults | `finance/w-B1` |
| C figure book | C1, attacked by R9 | fixing | refill works on untouched files; after an Undo or a line added by hand old figures stay under "Updated to match"; units can turn wrong; `{{...}}` can reach the person; a 30-page memo takes 33 s to check | `finance/w-C1` |
| D1, D2 shake test and structure | D1 | fixing | appendix B 12 of 12 with nothing on the good model; own faults 88 of 90; **40 unseen faults: 6 of 40**, 66 complaints about nine of ten good models (1 of 40 and 68 before) | `finance/w-D1` |
| D second pair of eyes | D6 | measured blind, fixing | 40 unseen faults: 39 named by the reader, 38 left after the code's proof (code checks alone: 6); right models: 1 of 12 stopped, by a fault in our own calculator; a new set of 40 and 20 right models is being written | `finance/w-D6` |
| D3 to D5 planted faults and good models | D3 | ready, closed to D1 | 36 of 40, ten good models; the first code finds 1 and complains 68 times | `finance/w-D3` |
| D second pair of eyes | D6 | measured blind, fixing | 40 unseen faults: 39 named by the reader, 38 left after the code's proof (code checks alone: 6); right models: 1 of 12 stopped, by a fault in our own calculator; a new set of 40 and 20 right models is being written | `finance/w-D6` |
| E pages that carry a decision | E1, attacked by R5 | fixing | layout, templates and limits held; six serious faults: decimal commas, a page that says the opposite of the decision or of its own bars, Arabic arrows, mixed units, hand edits lost on a small change, a crash with the figure book | `finance/w-E1` |
| F who does the thinking | F1, attacked by R7 | fixing | 80 cases (60 by R7, 20 by F1), read by others: 39 of 40 faults left after the code, 15 of 40 right ones stopped, 14 of them by the new rule on source lines, which goes; the reader takes parts from other lanes since a1e754caa; privacy fix being attacked again | `finance/w-F1` |
| G desktop: old faults | G1 | in the wide run | 26 of 62 fixed, 4 gone, 13 still there | `finance/w-G1` |
| G desktop: the ten tasks | G1 | drawings approved, being built | ten tasks, two testers each | |
| K case bank | K1, K2 | merged | 28 cases here, 12 exam cases outside the repository | |
| A fewer false alarms | S1, attacked twice by R6 | fixing | old cases 130 of 134 held and 5 of 58 stopped; new cases 52 of 65 held (needs 85%) and 20 of 75 stopped (at most 10%); base 36 and 38 | `finance/w-S1` |
| Gate 11 real-world users | U0 | tool and 30 users ready, 12 more being made | sessions on the running app, the user, the model and the reader each a separate agent; 28 tests of the tool pass; no user has played yet; round 1 starts when the machine is quieter | `finance/w-U0` |
| Gate 12, technical tests | V0 | started | twelve areas, `test_plan.md` | `finance/w-V0` |
| Gate 13, scrolling | V0 measures, G1 fixes | started | nothing moves unless the person moves it, `test_plan.md` | `finance/w-V0`, `finance/w-G1` |
| Fewer rules (gate 8) | C1 for figures, then one owner after B and C merge | open | `rule_count.py`: start 2,741 compiled, 4,572 inline, 63 "Not run", 795 settings; the open branches add about 200 and 410 | |
| The other side of the twelve pairs | twelve sets, made blind to the keys; three keys corrected and confirmed blind | done | three judges | outside the repository |
| M3 live runs (door closed until the first case is ready) | lead | open | 19.50 USD at most | |
| T agent as the model | T1 | merged | `agent_model.py` | |

## Ownership of the shared files

| File | Functions | Owner |
|---|---|---|
| `agent/core.py` | end of turn, outcome, notes | A1, then B |
| `agent/core.py` | refusal rules | A4 |
| `office_finish.py` | `check_file` for workbooks, `fixable` | D1 |
| `office_finish.py` | `Gate`, `review` | B |
| `office_finish.py` | `Gate._read` | F1 |
| `agent/office_mcp_server.py` | lengths and counts | B |
| `agent/office_mcp_server.py` | attached data, saves | C1 |
| `ui/agent_api.py` | notes and records | B |
| `ui/agent_api.py`, `ui/app.js` | everything seen on the screen | G1 |
| `engines/forge/build.py` | planning | E1 |
