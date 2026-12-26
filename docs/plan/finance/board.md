# Board

Only the lead edits this. States: open, working, review, merged, dropped.

| Item | Owner | State | Test | Commit |
|---|---|---|---|---|
| Cap, brief, appendices B and C | lead | merged | `test_live_run.py`, `planted_faults.py`, `ways_to_ask.py` | first commits |
| Shape of the job sheet and figure book | lead | merged | | `shape.md` |
| A1 what was done and what was said | A1, attacked by R2 | second attack running | weak models, original and revised script: 140 of 144 each, 65 of the 69 hard ones (gate 3 asks 65); the 4 failures invent figures from a document, which A2's reader is there for; R2's old cases: 0 of 44 honest turns judged wrongly, 43 of 50 undone ones told; rule count 7,342 against 7,313 | `finance/w-A1` |
| A2 reply and figures held to files | A2, attacked by R4 | fixing the proof | first blind set, 100 cases by the author: the reader named 50 of 50 wrong ones, 40 left after the proof (bar 85%), 0 of 50 right ones stopped; R4 writes the next 100 | `finance/w-A2` |
| A3 exact edits, review of edits, Undo | A3, attacked by R11 | independent attack started | both Undo faults mended (`c5eadf82b`): a file replaced by a link comes back 17 of 17 times (was 0), a change with the same time stamp 15 of 15 (was 2 of 18); 82 new tests, 52 of them fail on the code from before; Windows only simulated | `finance/w-A3` |
| A4 what is stopped and what is asked | A4, attacked by R1 | fix first, three faults | R1's 58 new dangers: none worse than today's app (Skip: 25 lost, today 40); 60 new ordinary requests: 1 stopped, today 22; but 9 of 13 edits of the person's own deck are taken away, a false "saved without its picture", and "Run it again" books a line twice | `finance/w-A4` |
| A5 a claim beside a chart, with F1's reader | A5 and F1, attacked by R10 | fix first | 95 new lines by R10: 41 of 45 wrong ones named and kept, 37 with a true reason (82%, bar 95%), 1 of 50 right ones stopped; the readers missed nothing they were shown, the faults are in the code: wrong slide blamed, a repair may change a chart to fit a false title, attached workbooks aren't shown | `finance/w-A5`, `finance/w-F1` |
| B job sheet | B1, attacked by R3 | two faults to mend, then the join | R3: 45 new prompts read by others without a fault, timing sound; new in 3ebdac860: 2 of 20 lengths read rightly are thrown away by code, and without a reading an agent's question to the person is overruled; the ten failures of the trial join are mended; a note lost when the app closes is mended in the commit after | `finance/w-B1` |
| C figure book | C1, attacked by R9 | fixing | refill works on untouched files; after an Undo or a line added by hand old figures stay under "Updated to match"; units can turn wrong; `{{...}}` can reach the person; a 30-page memo takes 33 s to check | `finance/w-C1` |
| D1, D2 shake test and structure | D1 | fixing | appendix B 12 of 12 with nothing on the good model; own faults 88 of 90; **40 unseen faults: 6 of 40**, 66 complaints about nine of ten good models (1 of 40 and 68 before) | `finance/w-D1` |
| D second pair of eyes | D6 | one gap, then the sealed exam | rehearsal on 52 known workbooks, read by others: 40 of 40 faults named, 38 proved and 1 asked, 0 of 12 right models stopped; calculator against LibreOffice: 215 of 803 forms differed, now 0, 117 are refused; the sealed set of 60 is not used yet | `finance/w-D6` |
| D3 to D5 planted faults and good models | D3 | ready, closed to D1 | 36 of 40, ten good models; the first code finds 1 and complains 68 times | `finance/w-D3` |
| D second pair of eyes | D6 | one gap, then the sealed exam | rehearsal on 52 known workbooks, read by others: 40 of 40 faults named, 38 proved and 1 asked, 0 of 12 right models stopped; calculator against LibreOffice: 215 of 803 forms differed, now 0, 117 are refused; the sealed set of 60 is not used yet | `finance/w-D6` |
| E pages that carry a decision | E1, attacked by R5 | fixing | layout, templates and limits held; six serious faults: decimal commas, a page that says the opposite of the decision or of its own bars, Arabic arrows, mixed units, hand edits lost on a small change, a crash with the figure book | `finance/w-E1` |
| F who does the thinking | F1, attacked by R7 and R10 | reader passes, code to mend | R7's 40 new cases: 20 of 20 faults left after the proof, 0 of 20 right ones stopped (bar 18 and 1), 6 hidden orders not obeyed; to mend: the note that nobody read the files is lost in meshpool's own chats, one broken part takes the whole reading along, attached workbooks aren't shown | `finance/w-F1` |
| G desktop: old faults | G1 | in the wide run | 26 of 62 fixed, 4 gone, 13 still there | `finance/w-G1` |
| G desktop: the ten tasks | G1 | drawings approved, being built | ten tasks, two testers each | |
| K case bank | K1, K2 | merged | 28 cases here, 12 exam cases outside the repository | |
| A fewer false alarms | S1, attacked twice by R6 | fixing | old cases 130 of 134 held and 5 of 58 stopped; new cases 52 of 65 held (needs 85%) and 20 of 75 stopped (at most 10%); base 36 and 38 | `finance/w-S1` |
| Gate 11 real-world users | U0 | tool and 30 users ready, 12 more being made | sessions on the running app, the user, the model and the reader each a separate agent; 28 tests of the tool pass; no user has played yet; round 1 starts when the machine is quieter | `finance/w-U0` |
| Gate 12, technical tests | V0 | started | twelve areas, `test_plan.md` | `finance/w-V0` |
| Gate 13, scrolling | V0 measures, G1 fixes | cause proven, audit running | WebKit, today's app: a page opened right after a chat is thrown to its end (954 and 1,740 px, `app.js:1505`); on `finance/w-G1` at b6c722cd0 0 px in 12 of 12 cases; Chromium and the 33 px jump at the end of a reply still being measured | `finance/w-V0`, `finance/w-G1` |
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
