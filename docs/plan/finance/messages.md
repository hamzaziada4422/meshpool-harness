# What the app says to the model

Every message from the app starts with `[meshpool]`. Since 0.0.55 each one has a kind (`agent/app_notes.py`), and each one is
written to the turn's log with its kind and its name (`app_note`).

- **Blocked**: a permission or a safety rule stopped a call.
- **Carry on**: the reply was cut off, empty, or stopped before the work began.
- **Fault**: provable from the files or from the turn's own calls. All faults go back together in one message. A second
  message goes out only while a file still doesn't open or a cell still shows an error; how a page looks when drawn is told
  once. What is left after that is one plain sentence to the person.
- **Opinion**: a taste, a guess, or anything found by the words of a text. The model never gets it, the person never reads
  it. It is in the turn's log and in `qa.json`.
- **Fact**: what a tool found out, or a budget that is nearly used up. No verdict on the work.

## When a turn ends in a work chat

| Message | Kind | What sets it off | Tests |
|---|---|---|---|
| A file the reply names is not on disk | fault | the disk | test_finish_recovery |
| The reply is in another language than the request | fault | a count of letters | test_finish_recovery |
| Every step failed, or a step failed and was not done again, under "done" | fault | exit codes of the calls | test_audit021_failed_steps |
| A file was asked for, the text stands in the chat, there is no file | fault | the disk | test_file_nudge |
| The model's own check failed and none has passed since | fault | exit codes | test_finish_recovery |
| A formula shows an error | fault | the recalculated cells | test_office_finish_gate |
| A limit the person set (slides, a total row, the template) | fault | the file | test_office_finish_gate |
| The file does not open, a total or a balance is off, words over words, a logic fault of the model | fault | the file (`office_finish.proved`) | test_one_review, test_planted_faults_fin |
| A typed figure is one digit off what the reader saw in an attached picture, which the file does not have | fact: the reader's figure goes in now, unless a printed total fits only the file's figure; one that no total proves is named to confirm; where another line of the same sum could have the same slip, that the total can't tell | the message and the cells (`photo_figures.near`) | test_photo_figures_0055 |
| That figure is still in the file after one send-back, and the reply doesn't give the other reading | nothing goes back; under the reply the person reads which cell to check, with both figures | `photo_figures.unsaid`, from `core._office_finish_gate` | test_photo_figures_0055 |
| Rows that differ from the data they came from, an old PDF, an empty chart | fault | both files | test_tester_findings_dec7d |
| A figure in the reply that differs from its cell | fault | the cell and the reply | test_edita_log_figures |
| A figure changed in one file still stands in another file of the chat | fault | the files before and after (`agent/left_behind.py`) | test_app_gets_out_of_the_way_0055 |
| A page looks broken when drawn | fault | what is measured on the page | test_look_review |
| "Shall I proceed?" in Full access, with `meshpool -p` or in CI, and nothing else is asked | carry on, once | the person gave leave beforehand | test_auto_mode_ci, test_nudge_budget |
| The reply or a call was cut off, the reply was empty, or the room went on thinking | carry on | the model's own stop reason (`agent/room.py`) | test_reply_room_0055, test_one_answer_saved_0052 |
| The reply announces a step, and nothing was made | carry on, once | the reply's last sentence | test_e2e_autonomy, test_nudge_budget |

## The 13 played cases

Each turn's files as the turn left them, its request and its reply, through the end-of-turn check of a file and the footer.
35 turns. These are finished files, so the table shows false alarms; what is caught in a broken file is `testkit/planted_faults.py`
and `testkit/bad_models.py`. "Then" is the different messages
the app of that evening sent the model during the play.

| Case | Turns | Files checked | Then | Fault messages now | Wrong ones now | Opinions, log only |
|---|---|---|---|---|---|---|
| Board pack (first play) | 3 | 3 | 1 | 0 | 0 | 0 |
| Board pack (second play) | 3 | 3 | 0 | 0 | 0 | 0 |
| Find the mistakes in this model | 2 | 2 | 0 | 0 | 0 | 0 |
| Credit: covenant reset | 2 | 4 | 0 | 0 | 0 | 0 |
| Budget against actual | 3 | 4 | 0 | 0 | 0 | 1 |
| Currency cover | 3 | 2 | 0 | 0 | 0 | 1 |
| Sector page | 3 | 3 | 0 | 0 | 0 | 0 |
| LBO | 3 | 3 | 3 | 0 | 0 | 0 |
| New quarter in somebody else's model | 3 | 1 | 1 | 0 | 0 | 8 |
| Results update | 3 | 2 | 0 | 0 | 0 | 0 |
| Month-end reconciliation | 3 | 2 | 0 | 0 | 0 | 0 |
| A few slides | 2 | 2 | 0 | 0 | 0 | 0 |
| Teaser and buyer list, with Arabic | 2 | 3 | 3 | 0 | 0 | 0 |

## Taken out: these were opinions

| Message | Why |
|---|---|
| "Go on" after a real question or an offer, "take up your own offer", "that tool does exist", "stop asking" | a question is the person's to answer; the words are no proof |
| A second model reads the memo, the letter or the contract | its view is an opinion |
| "These points of the request are not addressed" | compares words |
| "These figures are in no source" and "match no value in the workbook" | a figure can be worked out, or be the sum of two rows |
| "The memo does not name the open points" | compares words |
| Inputs without a source, a number in a formula, no checks sheet, no unit, no frozen panes, a row called a plug | how a model is best laid out |
| Banker's rubric on a valuation, apart from units, errors and an impossible value | taste |
| The budget for three such messages a turn (`MH_NUDGE_BUDGET`) | nothing is left to count |

The same rule holds for `check_workbook` and `check_deck`: a file with nothing provably wrong gets "Nothing to put right."

## What the person reads under a reply

One line: what was checked, and a fault that is left, in its own words with its place. Not the name of the kind of check
("the balance sheet does not balance" stood under a model that has none), not a command, not why a check of ours broke.

## Left as they are

| Where | Kind |
|---|---|
| `core.py`: content filter; `ui/carry_on.py` | carry on |
| `cicd.py`, `core.py` "Not run" for push, delete, off-limits calls; `after_build.STOP` | blocked |
| `agent_guards.py`: the same call again and again | blocked |
| `verify`, `critic.py`, `basecheck.py`, `stuck.py`, `flaky.py`, `envfail.py` | fault or fact, code chats only |
| `core.py` time, spending and step limits; `goal.py` | fact |
| `mcp_assist.py`: this call failed, there is a next page | fact |
| `pace.py`, `nofolder.py`, `styles.py`, `chat_text.py` (what kind of file is asked for; figures in a picture are read twice), `replytext.py`, `AUTO_NOTE`, `RESUME_NOTE`: sent with the request | context |
