# Board

Only the lead edits this. States: open, working, review, merged, dropped.

| Item | Owner | State | Test | Commit |
|---|---|---|---|---|
| Cap, brief, appendices B and C | lead | merged | `test_live_run.py`, `planted_faults.py`, `ways_to_ask.py` | first commits |
| Shape of the job sheet and figure book | lead | merged | | `shape.md` |
| A1 outcome and intent | A1 | working | `bad_models.py` 65 of 69 | |
| A2 reply held against the files | A2 | working | | |
| A3 exact edits, review of edits | A3 | open | | |
| A4 110 ordinary requests | A4 | working | `test_refusals_*` | |
| A5 chart claims, page faults | A5 | working | | |
| B job sheet | B1 | working | `ways_to_ask.py`, 100 new wordings | |
| C figure book | C1 | working | | |
| D1, D2 shake test and structure | D1 | working | `planted_faults.py` 11 of 12 | |
| D3 to D5 planted faults and good models | D3 | working | 36 of 40, ten good models | |
| D6 second pair of eyes | D6 | open | | |
| E pages that carry a decision | E1 | working | | |
| F who does the thinking | F1 | working | | |
| G desktop | G1 | working | ten tasks | |
| K case bank | K1 | working | 28 + 12 | |
| S1 false alarms and slips of the deck and workbook checks (found.md 3 to 5, 7 to 12) | S1 | working | | |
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
