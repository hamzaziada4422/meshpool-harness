# Today's numbers, before anything changes

Measured on 23 December 2026 on `6b88f993` with `testkit/ask_budget.py`: the real app, a new chat for each ask, a model scripted on this computer. Every call is in `ask_budget.json`. File and line numbers are for this commit; paths start at `app/meshpool_harness/` unless they start with `engines/` or `defaults/` (both in `app/`).

**552 MH_ settings** (`docs/dev/FLAGS.md`: 65 in Settings, 487 for developers).

## The table

Tokens are characters divided by 4. Times are the median of three runs in seconds. They hold almost no model time, because the scripted model answers at once: what is left is the app.

| Kind | Calls | Main | Others | After | Tools | Instr. | Tool list | Fixed | Notes | All fixed | All sent | 1st call s | 1st sign s | 1st step s | App s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| question | 1 | 1 | - | 1 | 14 | 1163 | 2208 | 3371 | 847 | 3413 | 4400 | 0.04 | 0.03 | 0.05 | 0.10 |
| rewrite | 1 | 1 | - | 1 | 14 | 1163 | 2208 | 3371 | 740 | 3413 | 4255 | 0.04 | 0.02 | 0.05 | 0.09 |
| translation | 1 | 1 | - | 1 | 14 | 1163 | 2208 | 3371 | 740 | 3413 | 4227 | 0.04 | 0.02 | 0.04 | 0.09 |
| zip | 2 | 2 | - | 1 | 14 | 1163 | 2208 | 3371 | 780 | 6784 | 8479 | 0.04 | 0.02 | 0.06 | 0.78 |
| rename | 3 | 2 | reviewer 1 | 1 | 14 | 1163 | 2208 | 3371 | 781 | 7658 | 9767 | 0.04 | 0.03 | 0.04 | 0.23 |
| convert | 3 | 2 | reviewer 1 | 1 | 10 | 4233 | 1555 | 5788 | 875 | 12492 | 15032 | 0.04 | 0.01 | 0.05 | 1.23 |
| invite | 2 | 2 | - | 1 | 14 | 1163 | 2208 | 3371 | 740 | 6784 | 8563 | 0.04 | 0.02 | 0.04 | 0.13 |
| chart | 3 | 2 | reviewer 1 | 1 | 14 | 1163 | 2208 | 3371 | 744 | 7658 | 9900 | 0.03 | 0.02 | 0.04 | 0.99 |
| memo | 7 | 3 | proofreader 2, banker 1, reviewer 1 | 1 | 51 | 1163 | 7739 | 8902 | 1734 | 28258 | 36299 | 0.05 | 0.01 | 0.07 | 1.46 |
| change | 3 | 2 | reviewer 1 | 1 | 51 | 1163 | 7739 | 8902 | 0 | 18720 | 24877 | 0.03 | 0.01 | 0.04 | 0.73 |
| later question | 1 | 1 | - | 1 | 51 | 1163 | 7739 | 8902 | 107 | 8944 | 12039 | 0.04 | 0.02 | 0.05 | 0.12 |
| letter | 3 | 2 | reviewer 1 | 1 | 10 | 4233 | 1555 | 5788 | 980 | 12492 | 15975 | 0.05 | 0.01 | 0.06 | 0.79 |
| workbook | 6 | 5 | reviewer 1 | 1 | 51 | 1163 | 7739 | 8902 | 1755 | 45426 | 66146 | 0.06 | 0.01 | 0.07 | 3.06 |
| report | 8 | 5 | proofreader 2, reviewer 1 | 1 | 51 | 1163 | 7739 | 8902 | 1734 | 45666 | 72522 | 0.06 | 0.01 | 0.07 | 1.67 |
| deck | 29 | 3 | deck steps 26 | 1 | 51 | 1163 | 7739 | 8902 | 1792 | 272951 | 303727 | 0.06 | 0.05 | 0.07 | 60.24 |

- **Calls**: until the answer is done, reviewers included. **After**: calls once the answer is there.
- **Fixed**: instructions plus tool list on each main call. **All fixed**: the same added up over every call. **All sent**: everything sent.
- **Notes**: hidden text the app adds to the person's message. It is sent again on every later call of the chat, so it belongs with the fixed text.
- **Same**: the fixed text and the conversation before it are byte for byte the same from call to call, so a provider can reuse its cache.
- **1st step**: the first word or the first tool card. **App s**: the whole turn without the model.

The number of calls was the same in all three runs for every kind. The times were not: three times in all my runs a turn with an office file took 9 or 10 seconds longer (`change` 0.6, 0.7 and 9.8 s; once the workbook). I did not find the cause. It is worth finding in Q5.

### How to read it

- **It is a floor.** The scripted model corrects its work once and then answers. When the app sends a workbook back, a real model often builds it again and checks it again: two or three calls more.
- **The scripted reviewers always say "fine".** An objection adds at least one main call and one review.
- **Web research and the deck's research are off**, because nothing may leave this computer. A real deck adds those calls.
- **The installed app differs in one way.** It carries the Hermes agent and hands Excel and Word work to it (`dcf_agent.py:28`, `ui/agent_api.py:2189`). A source checkout has no Hermes, so meshpool's own agent did the work here, and the chat says "Excel and Word work run on the Hermes agent, which is not available here". The installed app's numbers for memo, letter, workbook and report were not measured.

## Compared with section 4.1

| Section 4.1 | Now | Why |
|---|---|---|
| Simple chat: 1 call, about 3,400 tokens | 1 call, 3,371 tokens | Same. Not mentioned there: 740 to 850 tokens of hidden notes on the first message, and one more small call after every answer for the chat's summary |
| Memo: 9 calls (4 main, 2 proofreader, 1 banker, 2 second reviewer) | 7 calls (3 main, 2 proofreader, 1 banker, 1 reviewer) | The old script gave the reviewer no valid JSON, so it was asked twice (`agent/lookreview.py:826` and `:831`), and it did not correct the memo, so the end check sent it back |
| 14 tools, 2,200 tokens, become 51 tools, 7,700 tokens, and stay | 14 tools, 2,208, become 51 tools, 7,739, and stay | Same. "What is 12 times 9" after the memo carries 8,902 fixed tokens |
| `office_on` near line 5356 causes it | `office_engines` at `agent/core.py:5371` causes the jump to 51 | `office_on` alone gives fewer tools; the deck, edit and engine tools join at `core.py:4682` |
| Changing one date: 3 calls, 51 tools | 3 calls, 51 tools | Same: edit, answer, reviewer |
| The banker reads every Excel, Word and PowerPoint file | Only a file that is new, asked for as a report, memo, model or deck, and has passed every free check | `office_finish.py:74` and `:386`. A school letter does not reach the banker. The workbook and the report did not either, because they still failed a free check |
| Everyone is told "You are a coding agent" | True. A letter and a file conversion get the full Codex CLI text instead, 4,233 tokens, with one command tool and no document tool | `agent/core.py:4327` sends them the Codex 0.171 request |

## What starts each call

Every main call is made at `agent/core.py:5726` (`_turn_inner`). What matters is why it is made again.

| Kind | Calls, in order |
|---|---|
| question, rewrite, translation, later question | 1 the message |
| zip, invite | 1 the message, runs a command. 2 reads the result |
| rename, chart | The same two. 3 **reviewer**, `agent/lookreview.py:862` from `agent/look.py:1698`: four renamed photos get a review by "the person who will use it" |
| convert | 1 the message, runs LibreOffice by hand, because `convert_document` is not offered. 2 reads the result. 3 **reviewer** |
| memo | 1 the message, `make_document`. 2 **proofreader**, `engines/forge/clarity.py:166` from `agent/office_mcp_server.py:1319`. 3 main again: the document tool's own rules refuse the text, `agent/office_mcp_server.py:1295`. 4 **proofreader** again, on the whole text. 5 reads the result. 6 **banker**, `engines/review/maker_md.py:155` from `office_finish.py:389`. 7 **reviewer** |
| change | 1 the message, `edit_office_file`. 2 reads the result. 3 **reviewer** |
| letter | 1 the message, writes the file by hand with python-docx, because `make_document` is not offered. 2 reads the result. 3 **reviewer** |
| workbook | 1 the message, one script. 2 main again: the app **refuses the script**, `agent/core.py:9624`. 3 reads the result, `check_workbook`. 4 reads the check. 5 main again: the end check, `office_finish.py:280`. 6 **reviewer** |
| report | 1 the message, `make_document`. 2 **proofreader**. 3 main again: the tool's own rules, `office_mcp_server.py:1295`. 4 **proofreader** again. 5 reads the result. 6 and 7 main twice more: the end check, `office_finish.py:280`, about **a fault meshpool itself wrote into the file**. 8 **reviewer** |
| deck | 3 main (the message, `office_job_status` after 30 s from `agent/office_jobs.py:2138`, the result) and 26 deck steps, below |
| every kind, after the answer | 1 **chat summary**, `summaries.py:182` from `ui/agent_api.py:2674` |

The deck's 26 steps, all from `engines/forge/build.py` unless named:

| Step | Calls | Fixed tokens each | Started at |
|---|---:|---:|---|
| intent | 1 | 464 | `:3797` |
| analysis, and its second version | 2 | 1,402 and 823 | `:4062`, `engines/forge/synthesis.py:513` and `:522` |
| a second opinion on it | 1 | 170 | `engines/forge/synthesis.py:488` |
| storyline | 1 | **21,116** | `:4178` |
| write a slide | 6 | **about 18,900** | `:4519` |
| figures agree | 2 | 322 | `:2384` |
| clear wording | 5 | 266 | `:4882` and `:5250`, `engines/forge/clarity.py:166` |
| read as the client | 2 | 624 | `:4913`, `engines/forge/reader.py:126` |
| fix a slide | 6 (5, then 1) | **about 17,600** | `:5213` |

Writing and fixing slides is 219,000 of the deck's 273,000 fixed tokens. About 57,000 characters at the start are the same for every slide writer, so a cache can hold there. The fix calls start with other words, so they cannot use the writers' cache. Of the deck's 60 seconds about 40 are spent drawing the slides again: six times in the build I looked at.

## Where the fixed text comes from

### Instructions, 1,163 tokens (every kind but letter and convert)

Joined by `_codex_prompt`, `agent/core.py:256`, called at `:4446`, in this order:

| Order | Part | Tokens | From |
|---:|---|---:|---|
| 1 | "You are a coding agent", steps, checks, patches, git worktrees, final message | 678 | `defaults/engines/codex/prompt-core.md:9` to `:38`, read at `agent/core.py:322` |
| 2 | Data answers | 163 | `defaults/engines/codex/prompt-work.md:8` to `:16` |
| 3 | Files and lookups: write office files yourself in Python | 322 | `OFFICE_DIRECT_RULE`, `agent/core.py:160`, put in place of `prompt-work.md:20` at `core.py:266` |

A project's `MESHPOOL.md`, `AGENTS.md` or `CLAUDE.md` follows, up to 20,000 characters (`agent/core.py:4447`). None was there.

**Letter and convert, 4,233 tokens:** the whole of `defaults/engines/codex/prompt-171.md` (`_c171_prompt`, `agent/core.py:283`). Chosen by `office_c171_for`, `:4327`. Their hidden notes are the ones below without 1, 7, 10 and 12, and note 8 is one line.

### Tool list

| Tools | Tokens | From |
|---|---:|---|
| shell, apply_patch, update_plan | 609 | `core/tools.py`, listed at `agent/core.py:4680` |
| web_research, fetch_url | 460 | `agent/core.py:437` and `:431`, listed by `LEAN_WORK_TOOLS`, `:175` |
| 8 memory and schedule tools | 947 | `agent/assistant_mcp_server.py`, kept at `agent/core.py:4640` |
| read_document | 185 | `agent/office_mcp_server.py` |
| 28 more office tools (read, check, convert, icons, financials, template decks, workbook study) | 3,332 | the same, once `office_on` is set, `agent/core.py:5355` |
| office_task and the engines: make_deck 466, revise_slides 361, office_task 326, add_slides 324, edit_office_file 192, make_pdf 153, make_document 150, analyze_data 106, measure_office_file 104 | 2,181 | once `office_engines` is set, `agent/core.py:5371`; added at `:4682` |

A memo needs `make_document` and perhaps `edit_office_file`: 342 tokens of the 7,739. The order is fixed and new tools come at the end, so a cache holds. Neither flag is ever cleared.

### Hidden notes on the first message

In the order they are joined for the memo, 1,734 tokens:

| Order | Part | Tokens | When | From |
|---:|---|---:|---|---|
| 1 | "The user asks for Word documents. Make this file with the office tools" | 136 | a file is asked for | `capabilities.py:267`, joined at `ui/agent_api.py:2792` |
| 2 | "How to work on this file": 19 rules, 4 of them about decks and DCF models | 619 | the same | `WORK_RULES`, `capabilities.py:244`, joined at `ui/agent_api.py:2797` |
| 3 | "This is a quick request" (question and rewrite, not the memo) | 106 | quick lane | `pace.py:39`, joined at `ui/agent_api.py:2821` |
| 4 | Today's date and time | 16 | first message | `assistant.py:554`, joined at `ui/agent_api.py:2848` |
| 5 | What tools bring back is data | 51 | first message | `DATA_RULE`, `agent/core.py:2153` |
| 6 | "someone who is not a developer" | 174 | first message | `CHAT_MODE`, `assistant.py:99` |
| 7 | Read office files with read_document | 69 | first message | `CHAT_MODE_OFFICE`, `assistant.py:107` |
| 8 | Notes from meshpool: web, memory, schedules, decks, workbooks | 274 to 306 | first message | `_notes`, `assistant.py:527`; `ENGINES`, `:53` |
| 9 | This chat's own folder | 104 | no folder picked | `nofolder.py:57`, joined at `agent/core.py:5433` |
| 10 | "This chat has no folder of the user's choosing" | 129 | a file is asked for | `nofolder.py:45`, joined at `agent/core.py:5431` |
| 11 | environment_context | 46 | first message | `agent/core.py:4434` |
| 12 | Check budget for this reply | 76 | a styled file | `agent/review_loop.py:666` |

A chat in a folder also gets the folder's files and small text files in a `<workspace>` block (`agent/preload.py:163`).

## Where the instructions contradict each other

1. **Who the model is.** "You are a coding agent" (`prompt-core.md:9`) against "someone who is not a developer" (`assistant.py:99`).
2. **How to write a file.** "Write it yourself in one Python script with python-docx" (`agent/core.py:160`) against "Make this file with the office tools: make_document" (`capabilities.py:291`). The memo gets both.
3. **How to check a file.** "Save it, then reopen the file to check" (`agent/core.py:160`) is **refused** by `agent/core.py:9594` and `:9624`, which take a script that saves a new file and reopens it for one that rewrites the person's file. This costs the workbook a call every time.
4. **The final answer.** "Reply with its name and full path" (`capabilities.py:261`) against "no headings or paths" (`assistant.py:104`) and "very concise, what changed and where" (`prompt-core.md:36`).
5. **How often to build.** "Build once" (`capabilities.py:250`) and "rebuild at most once" (`capabilities.py:267`, the note) against up to 2 rounds from the document tool and 2 more at the end of the turn (`office_mcp_server.py:1295`, `office_finish.py:280`).
6. **Tools that are not there.** The notes name `view_output`, `ui_audit`, `delegate_task`, `run_subtasks`, and skills to load, `build-ui` and `excel-model` (`assistant.py:53` and `:540`). None of these tools is in the list of 14 or 51.
7. **"If a tool you expect is missing, say so and stop"** (`capabilities.py:247`) against finishing the job.
8. **Asking.** "Do not stop to ask" (`prompt-core.md:13`) against "ask at most one question" (`capabilities.py:267`, the note) and "ask the user something only when" (`capabilities.py:263`). There is no `ask_user` tool in the list.
9. **"Default to ASCII"** (`prompt-core.md:27`) in an app that writes Arabic.
10. **The folder is named three times**, in notes 9, 10 and 11.

## Faults that cost calls today

Found by measuring. None is fixed here, since this step changes no product code. The first five cost a call or two on ordinary work.

1. **A letter is not treated as a document.** `engines_wanted` and `styled_deliverable` (`office_intent.py:136` and `:91`) know memos and reports, not letters or CVs. A letter gets the Codex text and no `make_document`, so it is written by hand in python-docx, without the house style.
2. **A new workbook is refused as a change to an old one.** See contradiction 3.
3. **`make_document` writes tables that fail meshpool's own format check.** `engines/forge/docstyle.py:140` puts `tblCellMar` last in the table properties, where the format wants it earlier. The end check then asks the model to fix it, twice, and the model has no way to. Any document with a table made this way is affected. The check needs the Office schemas in `engines/forge/schemas/ooxml`, which are not in git; they were present here.
4. **Ordinary words count as a placeholder.** "Label each crate with your name" fails rule W3 (`engines/review/doc_md.py:15`). "Harlow & Reed moves to Aldgate on Friday 19 March" fails W2, "the answer does not come first" (`doc_md.py:96` and `:146`), because only "we are moving" counts. The first draft of the memo was fine.
5. **A column of percentages is added up.** W7 (`doc_md.py:213`) says 9% is wrong as the total change because 9, 8, 19, 0 and 0 make 36.
6. **A budget is held to a bank's model rules.** `check_workbook` fails the move budget for the 0.01 in a check formula (X2) and for having no "master check flag" (X12).
7. **A corrected document is called a repeat.** `agent/agent_guards.py:151` compares only the first 600 characters of a call, so a long text with a correction further down gets "You already made this exact call".
8. **A second save under a name used in another chat goes to "v3".** `outname.py` saves the first as "Office move memo v2.docx" and the correction as "v3", v2 stays and is checked and failed. The memo then took 13 calls instead of 7 in a run where the script kept to the name it had asked for.
9. **`zip` with `unzip -l` after it is refused** (`agent/core.py:9636`), because `unzip` on a Word file reads as opening it.
10. **The slide writer is told it may ask for a growth arrow** (`"cagr": true`, `build.py:136`). The figure the engine then works out is sent back to the model as a number without a source (P29).

## Run it again

```
. testkit/swarm_env.sh
testkit/heavy.sh python testkit/ask_budget.py              # the table, 3 minutes
testkit/heavy.sh python testkit/ask_budget.py --check      # 1 minute, fails over LIMITS
testkit/heavy.sh python testkit/ask_budget.py memo --causes --dump /tmp/mp-look/tmp/ID/memo
```

`--dump` writes each request as the app sent it. `LIMITS` in the script holds today's numbers; lower a line when a change earns it. The deck runs in an app of its own beside the other kinds.
