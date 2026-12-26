# Where words still decide

These places read the person's message with patterns and act on what they find. The one that hurts most stands first. "Patterns" is
counted in the code (compiled and inline ones; rows of a pattern table count one each). "In its place" is what could decide: the job sheet
(`engines/review/job.py`), facts (what the turn did, what is on the disk), or nothing.

The first count for 1 to 3 used 16 work orders and 4 questions written for this list: "Review the covenant tab and put the leverage limit at
4.5x", "Can you set the exit multiple to 9x?", "Is the WACC 8%? It should be 9%, please correct it", and so on. They are a small sample, made to
look for the mistake, and say nothing about how often it happens.

## 1 to 3, measured on requests written by others

82 requests: the 68 messages of the 28 cases in `testkit/finance_cases` and 14 finance ones of `testkit/asks` that are not held out. Sorted by hand:
49 ask for something to be made, changed or checked in files, 33 only want an answer. Each went through the real chat, played by a script that
reads four times and then writes a file. So the last two rows show what the app allows, not what a model would choose.

| | Work, 49: before | after | Answers, 33: before | after |
|---|---|---|---|---|
| read as "quick" | 1 | 1 | 20 | 20 |
| told "Do not create or change files" | 1 | 0 | 20 | 0 |
| tools taken away after 3 rounds or 25 s | 1 | 0 | 20 | 0 |
| read as "only look" (`report_only`): checks of a change off, "Shall I proceed?" ends the turn | 10 | 0 | 11 | 0 |
| read as a question (`is_question`) | 21 | 21 | 25 | 25 |
| a call written as text left unrun, and nobody told (2 or 3) | 25 | 0 | 25 | 0 |
| rounds the script got | 4 (1), 6 (48) | 6 | 4 (20), 6 (13) | 6 |
| the file was written | 48 | 49 | 13 | 33 |

Real work orders are longer than those of the first count, so few of them are "quick": 1 of 49, a request for a table in a second language.
The other two rules hit half of them.

A quick question, model calls before and after:

| How the model behaves | before | after |
|---|---|---|
| answers at once | 1 | 1 |
| looks once, then answers | 2 | 2 |
| looks until it is told to answer | 4 | 4 |
| looks 8 times whatever it is told | 4 | 9 |

The last row is the price. How often a real model does that has not been measured.

| | Place | What it decides | What happens to the person when it is wrong | In its place | Patterns |
|---|---|---|---|---|---|
| 1 | `pace.classify`: quick, normal or deep (`ui/agent_api.py` `_start_turn`, `agent/core.py` `pace_deadline`) | Whether a message sounds like a quick question. Then a hidden note asks for a short answer first, or for the whole job if it is one, and after 3 rounds or 25 seconds the model is reminded once to answer or to go on. | **Settled** (the table above). It takes nothing away any more: no tool, no time, no right to change a file. A work order that sounds quick gets a note it can ignore. With `MH_MODEL_FAST` set it still picks the fast model. | The sheet: with work on it there is no reminder. | 7 (6 compiled, 1 inline), and those of 5. Three more are gone, one of them dead. |
| 2 | `pace.report_only` | | **Taken out.** The checks look at what was changed. An offer or a question in the reply, or a reading of the message that finds no work, ends the turn; the notes that send the model on say to do only what was asked. | | 0 |
| 3 | `finishing.is_question` | Whether the message is a question. | It no longer decides whether a call written as text runs: one whose command, path or address stands in something the chat has read never does, and the model is told once (`agent/quoted.py`; UNFINISHED: what that costs on the 82 requests is not measured yet). It no longer accepts "I have no tool for that"; `intent.asks_to_look` is out. Still so: no goal starts by itself (`goal.auto_reason`), and the check for parts left undone is off (`finishing.unaddressed`). | The sheet for the parts left undone. | 1 (and `_DIGEST` beside it) |
| 4 | `office_intent.code_first`, `about_code`, `office_work` (`_CODE_ASK`, `_CODE_WINS`, `_CODE_NAME`, `_OFFICE_ASK`) | Whether a request is about code or about an office file. | With "Auto" the work can go to an outside agent without the office tools and checks. 8 of 9 finance requests were not seen as office work: "Model the asset class returns as a table", "Write a memo on the API revenue of Borealis", "Note the exception to the covenant in a short memo". | The sheet (kind of file). Until it is read: what is attached and what is in the folder. | 9 of the 53 in the file |
| 5 | `capabilities.needs`, `capabilities.edits` | Which kinds of file a message wants, or that it changes one: which tools and which note go with it. | The wrong note ("change that file and do not rebuild it") or no office tools in the first step. Since B1 the note no longer names a kind. | The sheet. Before it is there: always offer the office tools in a Chat, with no note. | 23 |
| 6 | `FILE_NUDGE`, through `_asks_styled_file` (`office_intent.styled_deliverable`), and `_BASE_ASKED_FOR`, `_TEMPLATE_NAMED` | Whether the turn owed a file and is sent back for it. | "Draft a letter to the bank and just write it here" is sent back to make a file. "I need the covenants as a document by noon" and "Put the covenants into Word for the committee" are not, when the file is missing. | The sheet's open file lines. `office_finish` asks for these already, so nothing is needed here. | 2, and 11 in `styled_deliverable` |
| 7 | `core._q`, with `_WEB_ASK` and `_WEB_LOOKUP` | Whether a Code-tab chat gets the web tools. "test", "error", "class", "branch" in a question keep them off. | "What did the last stress test of Borealis Bank find?" in the Code tab: the agent has no way to look it up and answers from memory. The Chat tab always has the tools. | Nothing: offer both tools in every Code chat. This changes the tool list of the Code benchmark, so it needs its own run. | 3 |
| 8 | `hrouter/signals.py` and `hrouter/route.py` | The kind of work, and with it the method text, the lane (chat or task) and the tools left out. | A finance request gets a developer's method. Fixed for messages that hold only documents (`only_documents`); without a file "the model is wrong" still reads as code. | Facts first: which files are attached or in the folder. Then the tab the person is in. | 55 (in `signals.py` 9 errors, 8 kinds of code work, 7 families, 10 variants, 8 single, 9 inline; in `route.py` 4), and 14 language names |
| 9 | `skills.search`, through `skills.catalog_text` | Which 3 or 5 skills are named as "likely relevant": shared words, a word in the name counts three times. One shared word is enough. | A skill for something else is suggested and read; the reply takes its form. Only with more than 15 skills. | Nothing: the list of names and `find_skill` are there, and the model picks. | 1 word splitter, 31 stop words |
| 10 | `file_net.wanted`, only when the sheet is not read (B1) | Which kinds of file the net may still save. | A file nobody asked for. B1 has settled it: without a reading nothing is saved by itself. | The sheet. | those of 5 |
| 11 | `goal.auto_reason` (`_NOT_A_JOB`, `_STEP_VERBS`) | Whether a list of three or more jobs runs as a goal, turn after turn. | A pasted list with the words "expected result" is no goal; a list in another language or with other verbs is none either, and nothing says so. Wrong the other way, a normal request gets a rubric to approve. | The sheet: number of files, decisions and tasks. | 2, and 51 verbs |
| 12 | `nofolder.asks_for_file` | Whether a chat without a folder gets the note on where files go. | The model may say that it has nowhere to save. | Nothing: `own_note` tells every such chat already. | those of 6, and 1 |
| 13 | `suggest.py` | The suggestion shown while typing (/review, /qa, /goal, a skill, an app). | A suggestion that does not fit. It does nothing until it is clicked. | Can stay. | 3 commands, 1 splitter, 2 word lists |
| 14 | `router/rules.py` | Which engine a request on the command line goes to (`meshpool run`, `meshpool route`). | The wrong engine makes the wrong kind of file. No app chat comes through here. | The kind of file the person gives (`--output-format`, `--engine`), else the sheet's reader. | 17 (6 rows, 4 constants, 7 inline) |
| 15 | `hrouter/classify.py`, with `harness_select.py` | Which agent runs a task. Off unless `MH_HARNESS_ROUTER=1`. | Nobody has it on. | Nothing: take it out with its setting. | 1, and what it takes from 8 |

**The order to take them out.** 1 to 3 are done, but for the two places named in 3.
4, 5, 6, 10 and 12 go together once the sheet is there before the tools are chosen. 7 and 8 touch the Code chats and need their benchmark. 15 can go at any time.
