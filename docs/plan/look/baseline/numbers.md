# Today's numbers, before anything changes

**Who fixes the faults below** (agreed with the lead of the first swarm, 23 December, 21:53; this goes before what an item text says)

- Faults 2 and 9 and contradiction 3: T2A of the first swarm, which removes `_office_read_steer`. Leave the refusal code in `agent/core.py` alone until it is merged.
- Fault 1 (letters and CVs as documents), and the rules behind 3, 4, 5 and 6 (table order in `docstyle.py`, `doc_md.py`, the workbook check): the documents session (WORD, EXCEL). `office_intent.py` is theirs and B7's. Q2 may offer the document tool for a letter from its own module, without editing that file. Q3 changes who reviews and how often, not those rules.
- Fault 7 (`agent_guards.py`, the key cut at 600 characters): Q2, that one place only, failing test first.
- Fault 8 (`outname.py`): Q2, after reading `agent/mine.py` on `origin/swarm/EDITS`, which decides when a chat's own file is written again. No second rule.
- Faults 10 and 11 (deck engine): the first swarm.
- The other nine contradictions: Q1.
- Q2, conditions: a weak model still finds a tool that is not listed (a scripted weak model, and `testkit/bad_models.py` on `origin/swarm/cloud-platform`); going back from many tools to few never breaks an edit that follows later in the chat; nothing changes in which steps ask the person; "draw me a fox" and "make the sky purple" with a picture attached, in English and Arabic, reach `make_image` at the first try. The code lives in its own module with a few lines in `core.py`.
- Q1, Q2 and Q3 are handed over one by one.
- Q2, 23:49: swarm/integration now sends `make_image` in a short form until a message is about a picture (`agent/make_image.py` SHORT, `core.tool_schemas`), and a shorter one follows. Build on that; do not make the tool conditional a second time.
- Q3, measured by the platform session on "change one slide" with a model that does everything right: 6 calls, 3 of them after the work (two separate reviewers with pictures, then the main model again only to "look at what you made", with the same reply). To prove at review: when the reviewers find nothing, that last call is not made and the reply stands; a small change to an existing file gets one reviewer, if the 25 faulty files show it catches the same; a real fault still reaches the model.
- What a reply may say about checks (codes, counts, reviewers, tool names, "Shall I keep polishing") is item QR, on top of `swarm/UXREPLY`. Q3 leaves `answer_note` and `_review_closing` to it, and only makes sure its own tool results and send-back messages carry no codes and never ask the model to report a check.

Measured on 23 December 2026 on `6b88f993` with `testkit/ask_budget.py`: the real app, a new chat for each ask, a model scripted on this computer. Every call is in `ask_budget.json`. File and line numbers are for this commit; paths start at `app/meshpool_harness/` unless they start with `engines/` or `defaults/` (both in `app/`).

**552 MH_ settings** (`docs/dev/FLAGS.md`: 65 in Settings, 487 for developers).

**Use these numbers to see what a change adds or takes away. They do not say what an ask really costs or how fast it is.** A sceptic checked the first version; what was wrong is put right here and listed at the end.

## The table

Tokens are characters divided by 4. Times are the median of three runs in seconds, with the lowest and highest for the whole turn. They hold almost no model time, because the scripted model answers at once: what is left is the app.

| Kind | Calls | Real | Main | Others | Waits | After | Tools | Instr. | Tool list | Fixed | Notes | All fixed | All sent | Pictures | Failing | 1st call s | 1st sign s | 1st step s | App s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| first ask | 1 | - | 1 | - | 0 | 2 | 14 | 1163 | 2208 | 3371 | 847 | 3455 | 4412 | 0 | - | 0.39 | 0.35 | 0.41 | 0.7 (0.6 to 0.7) |
| question | 1 | 3, 3, 2, 3 | 1 | - | 0 | 1 | 14 | 1163 | 2208 | 3371 | 847 | 3413 | 4400 | 0 | - | 0.04 | 0.02 | 0.05 | 0.1 (0.1 to 0.1) |
| rewrite | 1 | 1, 1 | 1 | - | 0 | 1 | 14 | 1163 | 2208 | 3371 | 740 | 3413 | 4255 | 0 | - | 0.03 | 0.02 | 0.04 | 0.1 (0.1 to 0.1) |
| translation | 1 | 1, 1 | 1 | - | 0 | 1 | 14 | 1163 | 2208 | 3371 | 740 | 3413 | 4227 | 0 | - | 0.03 | 0.02 | 0.04 | 0.1 (0.1 to 0.1) |
| zip | 2 | 4, 5 | 2 | - | 0 | 1 | 14 | 1163 | 2208 | 3371 | 780 | 6784 | 8479 | 0 | 0 | 0.04 | 0.02 | 0.04 | 0.6 (0.6 to 0.7) |
| rename | 3 | - | 2 | reviewer 1 | 0 | 1 | 14 | 1163 | 2208 | 3371 | 781 | 7658 | 9767 | 1 | - | 0.03 | 0.02 | 0.04 | 0.2 (0.2 to 0.3) |
| convert | 3 | - | 2 | reviewer 1 | 0 | 1 | 10 | 4233 | 1555 | 5788 | 875 | 12492 | 15032 | 1 | 0 | 0.04 | 0.01 | 0.05 | 1.1 (1.1 to 1.5) |
| invite | 2 | - | 2 | - | 0 | 1 | 14 | 1163 | 2208 | 3371 | 740 | 6784 | 8563 | 0 | - | 0.03 | 0.02 | 0.04 | 0.1 (0.1 to 0.2) |
| chart | 3 | - | 2 | reviewer 1 | 0 | 1 | 14 | 1163 | 2208 | 3371 | 744 | 7658 | 9900 | 1 | - | 0.03 | 0.02 | 0.04 | 1.0 (1.0 to 1.0) |
| memo | 7 | 18, 23 | 3 | proofreader 2, banker 1, reviewer 1 | 0 | 1 | 51 | 1163 | 7739 | 8902 | 1734 | 28258 | 36299 | 1 | 0 | 0.04 | 0.01 | 0.05 | 1.4 (1.2 to 11.2) |
| change | 3 | 8 | 2 | reviewer 1 | 0 | 1 | 51 | 1163 | 7739 | 8902 | 0 | 18720 | 24877 | 1 | 0 | 0.04 | 0.02 | 0.04 | 0.7 (0.5 to 1.3) |
| later question | 1 | - | 1 | - | 0 | 1 | 51 | 1163 | 7739 | 8902 | 107 | 8944 | 12039 | 0 | - | 0.03 | 0.02 | 0.04 | 0.1 (0.1 to 0.1) |
| letter | 3 | 12 | 2 | reviewer 1 | 0 | 1 | 10 | 4233 | 1555 | 5788 | 980 | 12492 | 15975 | 1 | 0 | 0.04 | 0.01 | 0.05 | 0.7 (0.7 to 0.8) |
| workbook | 7 | 26 | 6 | reviewer 1 | 0 | 1 | 51 | 1163 | 7739 | 8902 | 1755 | 54328 | 81119 | 2 | 2 | 0.05 | 0.01 | 0.06 | 2.2 (2.2 to 2.9) |
| report | 10 | - | 6 | proofreader 2, banker 1, reviewer 1 | 0 | 1 | 51 | 1163 | 7739 | 8902 | 1734 | 54964 | 89581 | 2 | 0 | 0.05 | 0.01 | 0.07 | 2.0 (1.6 to 2.2) |
| deck | 28 | - | 2 | deck steps 26 | 1 | 1 | 51 | 1163 | 7739 | 8902 | 1792 | 264049 | 296090 | 0 | 3 | 0.06 | 0.05 | 0.07 | 57.3 (54.6 to 66.2) |

- **Calls**: until the answer is done, reviewers included, calls that only wait left out. **Real**: the same count in the real runs before the work, one number for each run (below). **After**: calls once the answer is there.
- **Waits**: calls that only ask whether a long build is done.
- **Fixed**: instructions plus tool list on each main call. **All fixed**: the same added up over every call. **All sent**: all text sent. Both without the waiting calls (the deck's one carries 11,286).
- **Notes**: hidden text the app adds to the person's message. It is sent again on every later call of the chat, so it belongs with the fixed text.
- **Pictures**: page pictures sent to the reviewer. They are not in All sent: about 1,000 tokens each, worked out from the ledger.
- **Failing**: errors the app's own last check still finds in the file. The workbook's two and the deck's three are ones the app tells the model to leave alone.
- **1st step**: the first word or the first tool card. **App s**: the whole turn without the model.
- **first ask**: the first message after the app starts, on a new computer. Every other line is for an app that is warm.

The number of calls, tools and tokens was the same in all three runs for every kind.

### What a real model does

Counted from `live_calls.jsonl` (`deepseek-v4.1-flash`, the same product code), calls after the answer left out:

| Ask | Script | Real | What the real model did more |
|---|---:|---|---|
| question (lease) | 1 | 3 and 3 | searched the web and opened a page |
| question (VAT sum) | 1 | 2 and 3 | worked it out in a shell |
| rewrite, translation | 1 | 1, four times out of four | nothing |
| zip | 2 | 4 and 5 | 3 and 4 commands in place of 1 |
| letter | 3 | 12 | 9 commands in place of 1 |
| memo, in English | 7 | 18 | saved it three times, changed it three times, checked it three times |
| memo, in Arabic | not scripted | 23 | |
| change the date | 3 | 8 | read the file first and after, and checked it |
| workbook | 7 | 26 | 14 commands, 4 recalculations, 3 checks |
| report | 10 | 45 | saved it eight times, with a proofreader each time |

One or two runs of each ask, some worded differently, and the real chats had a folder. No real deck had finished when this was written. `ask_budget.py` reads the ledger again each time, so its column Real grows with it. So:

- **"Fewer calls" or "less fixed text"** may be claimed from `ask_budget.py`.
- **"Cheaper" or "faster"** only from real runs before and after (`testkit/live_set.py`).

### How to read it

- **It is a floor.** The scripted model gets it right at the second try. It does what the app asks when work is sent back, runs the check again and stops.
- **The scripted reviewers always say "fine".** An objection adds at least one main call and one review.
- **The scripted workbook never reaches the banker**, because the check for a master flag still fails. The real one did.
- **Web research and the deck's research are off**, because nothing may leave this computer. A real deck adds those calls.
- **A hidden second call.** A model that spends its whole output limit on thinking is asked again with three times the limit (`core/wire.py:659`). The app then remembers it for that model, on disk, and gives more room from the start (`core/modelcaps.py:304`). So a new computer pays for it once or a few times, and later chats do not. The script does it once, in **first ask**: 2 calls after the answer instead of 1. In the real runs, each on a new home, it hit the summary (limit 160) in about half of the chats and the banker (2,000, then 6,000) in both chats that had one.
- **Self-learning.** A turn with 6 tool calls or more, a stated preference, or every 8th turn starts one more call after the answer (`skill_learn.py:83`, from `ui/agent_api.py:2608`). The scripted turns stay under 6. The real memo chat and the real workbook each had one, of 2,056 and 2,437 tokens.
- **The deck's waits depend on how long the build takes.** The first wait is 30 s, each later one up to 100 s (`agent/office_mcp_server.py:58` and `:51`), and each adds a main call with 8,902 fixed tokens. One wait is right for builds of 30 to 130 s. A real build with 26 model replies in it may take longer.
- **Tokens are an estimate.** Real English text runs at 4.4 to 4.8 characters a token, so these are 10 to 20% high. For Arabic they are probably too low. What the model writes is not counted at all, and is about a third of the real cost.
- **The ledger's `prompt_tokens` leave out the tool list for two of the three models.** The same first request of the memo, 42,000 bytes with 30,955 bytes of tools in it, is counted as 2,494 tokens by `deepseek-v4.1-flash`, 2,493 by `meshpool-max` and 8,123 by `meshpool-fast`. So for the first two a shorter tool list will not show in live tokens or dollars, and the ledger's spend may be too low. Settle this with the gateway's bill, or measure Q2's saving with `meshpool-fast`.
- **A cache works with one model, not with the one the app uses.** The fixed text and the conversation before it are byte for byte the same from call to call, so a provider can reuse them. At 21:45 UTC the ledger showed cached tokens on 51 of 81 calls of `meshpool-fast` (72% of what was sent), on 1 of 307 calls of `deepseek-v4.1-flash` and on none of 33 of `meshpool-max`. Claim a saving only for a model where the ledger shows it.
- **Times are noisy.** Under about 30% is no change. Now and then a turn with an office file takes 9 to 17 s longer: here the memo took 1.2, 1.4 and 11.2 s, and the sceptic saw a workbook at 19.3 s. I did not find the cause. It is worth finding in Q5.
- **The installed app differs in one way.** It carries the Hermes agent and hands Excel and Word work to it (`dcf_agent.py:28`, `ui/agent_api.py:2189`). A source checkout has no Hermes, so meshpool's own agent did the work here, and the chat says "Excel and Word work run on the Hermes agent, which is not available here". The installed app's numbers for memo, letter, workbook and report were not measured.

## Compared with section 4.1

| Section 4.1 | Now | Why |
|---|---|---|
| Simple chat: 1 call, about 3,400 tokens | 1 call, 3,371 tokens in the script | True for rewrites and translations. A real model takes 2 or 3 calls for a question. Not mentioned there: 740 to 850 tokens of hidden notes on the first message, and one more small call after every answer for the chat's summary |
| Memo: 9 calls (4 main, 2 proofreader, 1 banker, 2 second reviewer) | 7 calls (3 main, 2 proofreader, 1 banker, 1 reviewer) | The old script gave the reviewer no valid JSON, so it was asked twice (`agent/lookreview.py:826` and `:831`), and it did not correct the memo, so the end check sent it back |
| 14 tools, 2,200 tokens, become 51 tools, 7,700 tokens, and stay | 14 tools, 2,208, become 51 tools, 7,739, and stay | Same. "What is 12 times 9" after the memo carries 8,902 fixed tokens |
| `office_on` near line 5356 causes it | `office_engines` at `agent/core.py:5371` causes the jump to 51 | `office_on` alone gives fewer tools; the deck, edit and engine tools join at `core.py:4682` |
| Changing one date: 3 calls, 51 tools | 3 calls, 51 tools | Same: edit, answer, reviewer |
| The banker reads every Excel, Word and PowerPoint file | Only a file that is new, asked for as a report, memo, model or deck, and has passed every free check | `office_finish.py:74` and `:386`. A school letter does not reach the banker. The scripted workbook does not either, because it still fails a free check |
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
| workbook | 1 the message, one script. 2 main again: the app **refuses the script**, `agent/core.py:9624`. 3 reads the result, `check_workbook`. 4 reads the check, `edit_office_file`: a number typed in a formula and no sources. 5 reads the result, `check_workbook` again. 6 reads the check and answers. 7 **reviewer** |
| report | 1 the message, `make_document`. 2 **proofreader**. 3 main again: the tool's own rules, `office_mcp_server.py:1295`. 4 **proofreader** again. 5 reads the result and answers. 6 main again: the end check, `office_finish.py:280`, about **a fault meshpool itself wrote into the file**; repairs it with a script. 7 reads the result, `check_document`. 8 reads the check and answers. 9 **banker**. 10 **reviewer** |
| deck | 2 main (the message, the result), 1 that waits (`office_job_status` after 30 s, `agent/office_jobs.py:2138`) and 26 deck steps, below |
| first ask | 1 the message. After the answer the summary twice: all 160 tokens went on thinking |
| every kind, after the answer | 1 **chat summary**, `summaries.py:182` from `ui/agent_api.py:2674`. In a busy turn also **self-learning**, `skill_learn.py:213` |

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

Writing and fixing slides is 219,000 of the deck's 264,000 fixed tokens (waiting call left out). About 57,000 characters at the start are the same for every slide writer, so a provider could reuse them. The fix calls start with other words, so they could not. Of the deck's 55 to 66 seconds about 40 are spent drawing the slides again: six times in the build I looked at.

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

A memo needs `make_document` and perhaps `edit_office_file`: 342 tokens of the 7,739. The order is fixed and new tools come at the end. Neither flag is ever cleared.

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
3. **`make_document` writes tables that fail meshpool's own format check.** `engines/forge/docstyle.py:140` puts `tblCellMar` last in the table properties, where the format wants it earlier. The end check then asks the model to fix it. No tool can, so it takes a script that rewrites the XML inside the file: 3 calls. Any document with a table made this way is affected. The check needs the Office schemas in `engines/forge/schemas/ooxml`, which are not in git; they were present here.
4. **Ordinary words count as a placeholder.** "Label each crate with your name" fails rule W3 (`engines/review/doc_md.py:15`). "Harlow & Reed moves to Aldgate on Friday 19 March" fails W2, "the answer does not come first" (`doc_md.py:96` and `:146`), because only "we are moving" counts. The first draft of the memo was fine.
5. **A column of percentages is added up.** W7 (`doc_md.py:213`) says 9% is wrong as the total change because 9, 8, 19, 0 and 0 make 36.
6. **A budget is held to a bank's model rules.** `check_workbook` fails the move budget for the 0.01 in a check formula (X2) and for having no "master check flag" (X12).
7. **A corrected document is called a repeat.** `agent/agent_guards.py:151` compares only the first 600 characters of a call, so a long text with a correction further down gets "You already made this exact call".
8. **A second save under a name used in another chat goes to "v3".** `outname.py` saves the first as "Office move memo v2.docx" and the correction as "v3", v2 stays and is checked and failed. The memo then took 13 calls instead of 7 in a run where the script kept to the name it had asked for.
9. **`zip` with `unzip -l` after it is refused** (`agent/core.py:9636`), because `unzip` on a Word file reads as opening it.
10. **A growth arrow nobody asked for is flagged as unsourced.** A column chart by year gets one by default, unless the slide says `"cagr": false` (`engines/forge/render.py:3145`). The slide writer is only told about `"cagr": true` (`build.py:136`), so leaving the word out does not help: +17.7% is sent back as a number without a source (P29) a second time. That is the deck's sixth fix call. The default or the check has to change, not only the instructions.
11. **The deck engine gets every fact twice** when the person's own message holds them: once from the message, once from the request with the same words (F1 to F8 and F9 to F16 on the storyline call).

## Since then: one more tool in every chat

The merge of `swarm/integration` (`6649abfe`) brought `make_image` into the list of every chat (`agent/core.py:177`): 15 and 52 tools, about 365 tokens more on every main call. Calls did not change. `ask_budget.py --check` found it by itself. `LIMITS` holds the numbers after that merge, so compare a change with those; the table above stays as the state before the work.

| Kind | Fixed, before | Fixed, after the merge | All sent, before | All sent, after the merge |
|---|---:|---:|---:|---:|
| question | 3,371 | 3,736 | 4,400 | 4,765 |
| letter | 5,788 | 6,139 | 15,975 | 16,677 |
| memo | 8,902 | 9,267 | 36,299 | 37,398 |
| workbook | 8,902 | 9,267 | 81,119 | 83,321 |
| report | 8,902 | 9,267 | 89,581 | 91,779 |
| deck | 8,902 | 9,267 | 296,090 | 296,824 |

Line numbers that moved with it: in `agent/core.py` 160 is now 162, 175 is 177, 256 is 258, 266 is 268, 283 is 285, 322 is 324, 431 and 437 are 436 and 442, 2153 is 2161, 4327 is 4336, 4434 to 4682 are one more, 5355 is 5369, 5371 is 5388, 5431 and 5433 are 5449 and 5451, 5726 is 5744, 9594 to 9636 are two more. In `ui/agent_api.py` everything from 2189 on is 33 more. `agent/look.py:1698` is 1701 and `agent/review_loop.py:666` is 655. All others are the same.

## Run it again

```
. testkit/swarm_env.sh
testkit/heavy.sh python testkit/ask_budget.py              # the table, 3 minutes
testkit/heavy.sh python testkit/ask_budget.py --check      # 1 minute, fails over LIMITS
testkit/heavy.sh python testkit/ask_budget.py memo --causes --dump /tmp/mp-look/tmp/ID/memo
```

`--dump` writes each request as the app sent it. The deck runs in an app of its own beside the other kinds.

**What `--check` stops.** `LIMITS` in the script holds today's numbers for calls, calls after the answer, fixed text, notes, all fixed text, all text sent and failing checks. Text moved from the instructions into the notes is caught: 2,040 characters put there made `memo` fail on notes and on all sent. Lower a line when a change earns it. A run also fails when a memo, change, report, workbook or deck is made without the tool for it, when the app did not check the office file, and when the file is not there. The script uses a tool to look tools up when it is offered one, and answers in words when it has no tools.

## What was corrected after the sceptic's check

1. The real model's calls stand beside the script's.
2. The script puts right what the app asks for and runs the check again. Workbook 6 calls became 7, report 8 became 10, and the last check's result is in the table.
3. `--check` has limits for notes, all sent and failing checks.
4. The script looks for a missing tool before it falls back on a hand-written script, and that fallback fails the run.
5. The hidden second call is counted, in a line of its own for the first ask.
6. The self-learning call is known and named.
7. Waiting calls are apart from the deck's steps, and the person's message now gives the figures the deck uses. `brief_ok` is only sent when the app asks for more.
8. Rates, pictures, output and the ledger's missing tool list are stated.
9. What the ledger shows about caches, in place of "a cache can hold".
10. The cause of the growth arrow.
11. Ranges for the times, and a cold start.
