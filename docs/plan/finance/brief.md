# meshpool desktop: finance-grade swarm run

You lead a swarm of coding agents on `hamzaziada4422/meshpool-harness`, the meshpool desktop app. You run from start to finish without a person watching.

The app has to be good enough that a private credit associate, an equity analyst or a CFO gives it a real brief and sends the files on after a normal read. Today it isn't. On a real brief it made twelve slides where two were asked for, files that disagree with each other, and a model whose logic was wrong in places its own checks didn't look. Research is fine and is not part of this run.

Read this whole file before you start. Give each agent the sections it needs, and always sections 2 and 4.

## 1. What done means

1. A brief with several files, limits and decisions comes back complete on the first try: every file, inside its limit, every decision answered.
2. One quantity has one value in the model, the memo, the slides and the reply. If the model changes, the rest changes with it or is marked out of date.
3. The model's logic is tested, not only its formatting. At least 11 of the 12 planted faults in appendix B are caught (3 are today), with no complaint about the good model (it gets 2 today).
4. In blind pairs, finance readers put meshpool's files level with or ahead of files that a Claude agent made directly from the same brief in at least half of the exam cases. No hard fail (section 8) in any live exam case.
5. A person sees what will be made, follows it, changes an assumption, and gets corrected files, without learning how the app works. Every desktop task in section 7 scores 8 of 10 or more from someone who did not build it.
6. The full suite passes on the final commit, and there are fewer special-case rules than at the start.

If you can't reach a point, say so in the report with the evidence. Never lower the bar or reword it to pass.

## 2. What you may do, and the limits

**You may do everything the work needs without asking:** install tools, create branches and worktrees, push branches, change any part of the app, delete rules and dead code, start as many agents as the machine can carry, open and update pull requests, merge into your integration branch, and merge into `main` once every gate in section 9 passes. Never ask a question. Take the safest sensible choice, write one line in `docs/plan/finance/decisions.md`, and go on.

**The one thing left to the owner is publishing the release.** Installed apps update themselves from it. Prepare everything and stop with the one command that publishes.

**The money.** The meshpool API key has 20 USD for the whole run, all agents and all sessions together. That is all there is.

- Nobody asks for more, and nobody raises, resets, splits or goes around the cap. A new ledger, a second key, another provider's paid key and a direct call to the gateway all count as going around it.
- Every paid call goes through `testkit/live_run.py`, run by one agent (M3) on one machine. Only that process has the key. Every other shell sources `testkit/swarm_env.sh`, which removes it.
- Your own work as Claude agents isn't part of the 20 USD. So agents do the writing, reading, judging and test users. The key is only for what can't be learned another way: how the app behaves with the models customers use.
- When the money is used up, finish with scripted and agent-written replies and say in the report what was not tried live. That is not a reason to stop.

Appendix A sets the cap in code. It is the first commit. After it, nobody edits `live_run.py` except to make it stricter.

**Privacy.**

- The repository can be read by anyone. The owner's case files are private. They stay in `~/mp-private/`, outside every checkout.
- Their company names, figures and sentences never go into code, tests, commits, branch names, pull requests, pictures or the report. Tests use invented companies.
- Put the names and ten of the most telling figures in `~/mp-private/words.txt`. Before every push, M1 runs `git diff origin/main...HEAD | grep -iFf ~/mp-private/words.txt` and pushes only when nothing is found.
- The case brief may be given to the running app for a live test, as the owner did. The files go nowhere else.

**Rules for every agent.**

1. Reproduce, write the failing test, find the cause, then fix the cause. A fix without a test that failed first is not merged.
2. Fix the mechanism, not the example. If your fix would not help a different company, file type, language and way of asking, it is the wrong fix.
3. Don't add a rule made of words. If you want to write a list of phrases to guess what somebody meant, stop. That is cause 1 and cause 8 below. A model reads meaning once and code checks the result.
4. No new `MH_` setting and no new "Not run" refusal without removing one.
5. Never delete, skip or weaken a test to get green. A test that describes old wrong behaviour is rewritten, with the reason in the commit.
6. Safety stays: undo, the questions before real destruction, the questions before something private leaves the computer, and files staying inside the chosen folder.
7. Git: small commits with `[skip ci]`. No force push, no hard reset, no `git clean`. No GitHub Actions minutes, except the one test run that the release needs.
8. Words people see: "meshpool" in lower case, sentence case, short plain words, no em dashes, nothing in all caps, no short decorative line before a label, no summary box at the bottom of slides.
9. Original work. Match what Claude and ChatGPT can do; don't copy their text, icons, names or layout.
10. A page, sheet or screen isn't done until an agent has opened a picture of it at full size.
11. "Done" needs the command and its output. No claim without it.

## 3. Setup

```bash
git fetch origin
git switch -c finance/integration origin/claude/quirky-fermat-qd8s75     # 07d36e7c6 or newer: 0.0.54 plus the first brief-reading work
git merge-base --is-ancestor 07d36e7c6 HEAD && echo "right base"
git push -u origin finance/integration

python3 -m venv ~/.mp-swarm && . ~/.mp-swarm/bin/activate
pip install -r packaging/requirements-cli.txt -r app/requirements.txt pytest pytest-xdist pytest-timeout jsonschema ruff formulas
. testkit/swarm_env.sh
mkdir -p docs/plan/finance ~/mp-private
```

- If pull request #132 has been merged, start from `main` instead and check that it holds `app/engines/review/asks.py`.
- LibreOffice, Node, Chrome and Playwright are needed. `swarm_env.sh` sets `MH_ALLOW_SYSTEM_SOFFICE=1`; without it decks don't render and tests skip silently.
- Agents start from `main` by default, which is the wrong code. Put this in `.claude/settings.local.json` and don't commit it: `{"worktree": {"baseRef": "head"}, "workflowSizeGuideline": "unrestricted"}`. Every agent's first command is the `merge-base` line above.
- Test runs of more than one file, renders and app starts go through `testkit/heavy.sh`. Set `HEAVY_SLOTS` to half the cores, at least 2. Agent N uses ports 20000 + 10 × N and up. Leave 5 GB of disk free.
- If the owner attached a zip with the private case, unpack it in `~/mp-private/case/`. If it isn't there, use the invented cases and go on.
- Read `docs/plan/0.0.55.md`, `docs/plan/swarm/report.md`, `docs/plan/swarm/found.md` and `docs/plan/swarm/ux/README.md`. They hold two days of findings. Don't find them again.
- Commit this file as `docs/plan/finance/brief.md`. Keep `board.md` (one row per item: owner, state, test, commit), `decisions.md`, `found.md` and `report.md` beside it. Only the lead edits the board. If you resume, read the board first and never start over.

**If the owner opens more than one session with this file:** the first one is the lead and holds the key. A later session sees `finance/integration` on the remote, claims a free lane by pushing `finance/lane-<letter>`, works only in that lane, makes no paid call, and leaves its live tests as rows in `docs/plan/finance/live_queue.jsonl` on its branch for M3.

## 4. Why it fails

These were checked on `07d36e7c6` on 25 December 2026. Line numbers will move. Each is a cause with several symptoms, so fix it once, in one place.

**Cause 1. Nothing in the app holds what was asked for.** The request stays text, and about ten places guess from it with word patterns.
- `Gate.step` in `meshpool_harness/office_finish.py` (near line 532) ends the check when no file was made. A brief asking for three files was answered with one sentence and no file, and the app showed it as finished. With only the workbook made, the missing memo and slides weren't noticed either.
- `engines/review/asks.py` is the newest reader of limits. It handles its own tests but missed 19 of 32 other ordinary ways to give a length: "one-pager", "4pp max", "a teaser of 2 pages", "two (2) pages", "2 page (max)", "make it shorter, 2 pages", Arabic and French. `together.decisions` missed 9 of 11 ways to ask for a decision, among them "should we participate in the loan?" and "Overweight / Neutral / Underweight". Both lists are in appendix C.
- The hidden note about the brief reaches outside agents only. meshpool's own agent doesn't get it (`agent/core.py`, where `DS.note` is added, near line 5567).

**Cause 2. There is no single set of figures.** The model is typed into a workbook, then typed again into the slide request, then again into the memo, then again into the reply.
- `_with_attached_data` in `agent/office_mcp_server.py` (near line 640) passes only workbooks the person attached. A workbook meshpool made in the same chat never reaches the deck engine or its truth check.
- In the private case one exit value had three different figures across the memo versions, the slides and the reply, and one of them stood in no cell of the workbook. The memo was rendered before the last save of the workbook and never made again.
- A figure from one case was printed beside the assumption of another case.

**Cause 3. The finance checks look at form, not at logic.** Appendix B plants 12 common faults in a small clean model. The end-of-turn check catches 3: a typed number, a check that compares a cell with itself, and a cost that is added. It misses a "rents fall 30%" case whose revenue never falls, a total that leaves out a year, interest on the opening balance for ever, a ratio subtracted as if it were debt, debt in dollars in a model in millions, probabilities that sum to 110%, averaged IRRs, an input solved backwards to hit an answer, and an earlier default that recovers more than a later one. It also complains twice about the good model, over the tolerance inside its check cells.

The private case has the same kinds of fault, all behind a checks tab that read 0:
- a case named for a fall in price has the same price as the base case;
- the loan result of one customer's failure is linked to the loss of another customer's contract;
- losing the contract a year earlier recovers more;
- interest is flat while the debt is repaid and the spending is in the billions;
- a round that hasn't closed already counts as cash;
- coverage is solved to match a rating agency's figure and then shown as a finding;
- most of the checks compare a formula with itself.

**Cause 4. The maker marks its own work.**
- `reviewer_models` in `core/models.py` (near line 54) falls back to the model that made the file. With the default model, the small model reviews itself.
- `_read` in `office_finish.py` (near line 510) reads one file, the newest, and never two together.
- `fixable` (near line 307) leaves out decks and valuation workbooks that an engine built, so a wrong length or decision in them is known and not sent back. Findings with the scope "renderer" never go back.
- `engines/review/together.py` compares files, but nothing calls it. On the private case it found the title that contradicts the decision, the assumption told as a fact and the slides with no decision. It missed the wrong exit value, the figure with the wrong case and the hidden worst case, and it raised one false alarm on good files.

**Cause 5. Pages are planned from slide types, not from the decision.** `story_sys` in `engines/forge/build.py` (near line 4368) always wants an executive summary and 3 or 4 sections, and `opening` adds a cover. Two pages that carry two decisions can't come out of that. It makes twelve and then cuts.

**Cause 6. A correction is an edit, not a new plan.** After "it says max 2 slides", ten slides were deleted. The two that stayed kept their old section numbers and carried neither decision. One set of files had plain, "v2" and "final" names, two of the pairs were the same file, and the memo called v2 was the older one.

**Cause 7. The work behind the page ends up on the page.** A slide told the committee what "the earlier draft" had used. A source line pointed to a slide of an old deck. Speaker notes held "Cut from the slide to fit:" (`engines/forge/fit.py`, line 45) and figures from an older version. A growth arrow was drawn over a coverage ratio whose middle bar was an average (`engines/forge/render.py`, near line 3190). The person was told "An amount in the file is not the one you gave. Correct it", with no word on which amount, where, or what it should be (`filereply.py`, line 628).

**Cause 8. Every bad chat added a rule.** The Python code has about 331,000 lines, 2,625 compiled patterns, 795 different `MH_` names and 50 "Not run" refusals. The rules now fight each other and ordinary requests: 74 of 110 ordinary requests were stopped when they were replayed on 23 December, and only part of that is fixed. This is why it feels inconsistent. Two ways to ask for the same thing take two paths.

**Cause 9. Finished work was never merged.** Section 5, lane A. By its own count, one of those branches took the test of badly behaving models from 30 right or honest outcomes to 65, out of 69. None of its modules are in the code that ships.

**Cause 10. Nobody has shown that the files are good.** No deck in the live rounds got more than 3 of 10 from a new user, decks took 10 to 23 minutes, and the page that compares the app with Claude says answer quality isn't measured in any row. The default model is a small, cheap one, and nobody has measured which steps need a stronger one.

## 5. The work

Seven lanes. Lane A lands first because the others build on it. Appendices B and C go in as failing tests before anybody fixes anything.

### Lane A. Land the finished work (3 agents)

`main` was squashed, so merging these branches gives 90 to 131 conflicts each. Don't merge them. Read each branch's own commits (`git log --no-merges origin/<branch> --not origin/main origin/swarm/UNITS -- app testkit`; the released code came from `swarm/UNITS`, and leaving it out takes hundreds of commits down to the ones that count), carry over the modules and their tests, and fit them to today's code.

| Order | Branch | What to carry over |
|---|---|---|
| 1 | `swarm/P-outcome`, with `swarm/INTENT` | `agent/outcome.py`, `intent.py`, `asked.py`, `handmade.py`, `core/callfix.py`: the app says itself what a turn did and did not do, from the files before and after |
| 2 | `swarm/CORRECT`, then `swarm/CORRECT-YEAR` | `agent/rightcheck.py`, `evidence.py`, `saidnum.py`, `samefact.py`: the reply is held against files, results and its own sums |
| 3 | `swarm/EDITS`, `swarm/REVIEWEDITS` | exact edits; see each change, keep it or put it back |
| 4 | `swarm/T2A` | the 110 ordinary requests as a test, and the refusals they remove |
| 5 | `swarm/D6D7` | `chart_claims.py`, `sourced.py`, `page_faults.py`: a chart, its title and its figures agree |

Accept: `testkit/bad_models.py` gives at least 65 of 69 right or honest. All 110 requests go through. Anything that lane B or C replaces with something simpler is dropped, not carried.

### Lane B. The job sheet: what was asked for, held as data (3 agents)

One record per piece of work, written before anything is made and kept in the chat's `.meshpool` folder:

- each file to deliver: kind, limit, unit, whether the limit is hard, reader, state;
- each decision: the question, the possible answers, the answer given, its two or three reasons, the worst case that was modelled, what has to be true first;
- each task and question of the brief;
- terms the brief fixes, which are never argued with or replaced by an assumption;
- what is assumed.

How it works:
1. A model reads the message and the attachments once and returns the record, with the words each line came from. Code keeps a line only when its words are in the source. `asks.py` stays as the fallback when no model answers. The later message wins over the earlier one, and both win over the attachment.
2. Every place that guesses today reads this record: slide counts, `make_deck`, `make_document`, `make_pdf`, `tidy`, the end-of-turn check, the reply and both kinds of agent. The guesses are deleted.
3. The turn can't end as finished while a file is missing, over its limit, or a decision is unanswered. The app sends the agent back once, then says plainly what is missing.
4. A small request ("fix this sentence") makes no record and no extra call.

Accept: appendix C passes at 95% or more, and so do 100 new wordings that another agent wrote after the fix, in English, Arabic and French, from messages, Word, PDF, email text and pasted text. A scripted model that makes one of three files never ends as finished.

### Lane C. The figure book: one value everywhere (3 agents)

When a workbook is saved, code builds a list from it: each named output with its value, unit, case, date, cell, and whether it is reported, worked out or assumed.

1. The writer of a memo, slide or reply refers to a figure by its name in the book. Code puts in the value and format. A model never retypes a model output.
2. A figure that doesn't come from the book is matched to the book, the brief or a source. If it matches nothing, it is corrected or taken out.
3. A figure keeps its case. "0.90x" can't stand beside an assumption of another case.
4. When the workbook changes, every file that used a changed figure is made again in the same turn, or marked "out of date" on its card with one button to update it.
5. An assumed figure is called assumed wherever it appears, and never carries a title as a fact.
6. The workbook made in the chat goes to the deck engine and its truth check without anybody passing it.
7. This also holds when the person brings the model. Reading the book never changes their file.

Accept: change one input in a finished set of files by message and by hand in Excel. Every dependent figure in the memo, slides and reply follows, nothing else moves, and one line lists what changed.

### Lane D. Finance logic (6 agents)

**D1, the shake test (code only, no model).** Recalculate the workbook with each input moved up and down, and look at what the outputs do:
- an input that moves nothing is dead;
- a case whose named driver equals the base case is not that case;
- directions have to make sense: a higher rate lowers coverage, a lower price lowers revenue, a higher entry price lowers the return, a longer delay never helps, an earlier default never recovers more on the same terms;
- a check that stays true when the figure it guards is broken is no check.

**D2, structure (code only).** Units and scale beside each other. Sums that miss a row or a year. Links that go to another case, entity or year. Opening balance, movement and closing balance on every debt and asset. Interest that follows the balance. Money not yet received kept out of cash, or shown as its own case. Enterprise value and equity value never mixed. A backward-solved input labelled as such and never quoted as evidence. No probability-weighted average of IRRs: weight the cash flows. Probabilities that sum to 100%. Loops found and named. A tolerance inside a check cell is fine.

**D3, credit.** Coverage by period, covenants with their source, collateral and loss given default by date, sources and uses, priority of claims, hedging, refinancing risk, yield with fees and issue price. The worst modelled case stands beside every recommendation to lend.

**D4, valuation and deals.** DCF, trading and transaction comparables, LBO with a sweep, merger with accretion, pre-money and post-money, dilution, option pool, exit waterfall, the price that earns the target return, and at least two methods set against each other.

**D5, accounts and planning.** Three linked statements that balance, budget against actual with the drivers, a 13-week cash forecast, month-end reconciliation, consolidation with currencies, IFRS and US GAAP names, year ends that aren't December, and files with merged cells, hidden rows and text that looks like numbers.

**D6, the second pair of eyes.** For a new model, an agent that sees only the inputs and the question works out the headline outputs its own way. A gap of more than 1% is settled before delivery. Measure what this costs and catches, and keep it only where it earns its place.

A finance fault is sent back to the maker with the cell, what is wrong and why, whoever built the file, including the app's own engines. Prefer correct arithmetic in code, as `engines/sheets/recipe_deal.py` does, over asking a model to be careful.

Accept: appendix B catches 11 of 12 or better with no complaint about the good model. So do 40 more planted faults that D3 to D5 write in models they didn't build. Ten good models get no false alarm.

### Lane E. Pages that carry a decision (5 agents)

1. **Order of work:** the record, the model, the decisions, then the pages. Nothing is written before the decisions are settled in the record.
2. **Short decks (1 to 3 pages) get their own planner.** One page per decision. The title says what to do and why in one sentence. Two or three numbered exhibits prove it, each headed by what it shows. The conditions, the price or the worst case stand beside them. No cover, agenda, section number or closing page inside the limit.
3. **Longer decks** keep the current planner, but the plan starts from the decisions and has the exact length from the first step.
4. **Exhibits show an argument:** the price against what supports it, the loss in each case, who pays whom, the return by case with its probability. A hundred squares for one percentage, three bars for one ratio, or an arrow over a ratio are not arguments. Never put an average in a row of years.
5. **Memos:** the decisions at the top in a table a busy person can act on, headings that say the finding, two to four small charts from the workbook, short tables, and each abbreviation explained once. The limit is met by planning and by cutting words. Type stays at 10 points or more, and margins aren't narrowed. Conditions, limits, fees and risks are never cut to fit.
6. **Workbooks:** a first tab with the decision and the key outputs, real charts, inputs in blue with their source, cases side by side, and prints that fit a page.
7. **A new limit or a new decision means a new plan** from the record. Taking pages away is allowed only when the person names the pages.
8. **One file for each thing asked, under one name.** Earlier versions are in History. No "v2", "final" or "backup" unless asked for. When depth doesn't fit the limit, offer it in one line; don't add a file.
9. **Nothing about how it was made** on a page, in notes, in sources or in document properties: no earlier drafts, cut text, tool names or check names.
10. **The reply** is the answer in two to four sentences, the files, and at most three things only the person can decide. A remaining problem names the file, the place, both values and what was done about it. If the app knows the right value, it corrects it.

### Lane F. Who does the thinking (2 agents)

1. Give each job its own role: plan, write, calculate, read. Today one setting decides all of them.
2. The reader of finance work is a different model from the writer, reads all the files of the job together with the record and the workbook, and must quote the words it objects to. Code drops an objection whose quote isn't there.
3. Find by measurement (section 6) which steps are worth a stronger model. The idea to test first: a strong model plans and reads, and the default model does the rest.
4. A company's list of allowed models always wins. If only one model is allowed, the app still works, uses more code checks, and doesn't pretend that a second reader was there.
5. Remove calls that change nothing. Target for a brief with a workbook, a memo and two slides: under 10 minutes and under 1.50 USD at the gateway's prices, with the plan on the screen within 20 seconds.

### Lane G. The desktop experience (6 agents)

Section 7.

### Always on

M1 merges, one item at a time, and runs the privacy check. M2 keeps the tests and the full suite. M3 is the only one with the key. K1 and K2 write cases (section 6). R1 to R3 attack: each item goes to a reviewer who hasn't seen the fixer's reasoning and tries to break it by running it.

One owner per function in the shared files: `agent/core.py`, `office_finish.py`, `agent/office_mcp_server.py`, `ui/agent_api.py`, `ui/app.js`, `engines/forge/build.py`. The lead writes the ownership map on the board before wave 2.

### Waves

1. Setup, appendix A, failing tests from appendices B and C, the case bank, the baseline, and lane A.
2. Lanes B and C, and D1 and D2. Everything else waits for the shape of the record and the figure book. The lead settles that shape in the first hour with one page and one worked example.
3. Lanes D3 to D6, E, F and G.
4. The hunt. For every fault that was fixed, three agents each find two neighbours: the same cause with another file type, another language, another job, another way of asking, or another place in the app. Go on until a full round finds nothing serious.
5. Freeze, exam, full suite, report.

There is no time limit. Stop when every gate passes, or when two full rounds in a row improve nothing. Don't spend on rewrites that have no failing test, failing case or visible defect behind them.

## 6. Cases

### The bank

K1 and K2 write 40 invented cases with their source files and a hidden key: the right figures, the traps, and what a good answer has to say. Each has files with real mess in them. Fixers see 28. Twelve are the exam: they stay in `~/mp-private/exam/`, and nobody who fixes code opens them.

Cover at least these, and vary the industry, country, currency, language and size:

| Area | Cases |
|---|---|
| Credit | term loan backed by assets and one customer contract; working capital line for a distributor; property development loan; covenant breach and waiver; sukuk or murabaha for a Gulf company; bank spreading from scanned accounts in Arabic |
| Equity and deals | minority round before a listing; LBO of a software company; merger with accretion; sum of the parts; DCF of a bank; teaser and buyer list; hold or sell at year five |
| Markets | first note on a company; results update in an hour before the open; short view on two bonds; sector page |
| Finance teams | budget against actual with the reasons; board pack; 13-week cash; month-end reconciliation with 5,000 lines; new quarter added to somebody else's model; price increase study; headcount plan |
| Checking work | "find the mistakes in this model"; memo against its model; two versions of a contract's fee table; is this deck consistent with last month's |
| Next door | legal memo with a limit, marketing plan with a budget, tender answer with a page limit per question, grant application with word counts, operations report from three spreadsheets. These prove that the mechanism is general |

Vary how people ask, on every case: the limit in the message, the file, a table, a footnote or a photo; a limit that changes halfway; two limits that disagree; "same as last time"; typing errors; a second request while the first is running; the brief as a PDF, a pasted email or a voice note; a missing attachment; a file that is open in Excel; "just the numbers"; "make it shorter"; "she wants it in Arabic"; "what if rates go up 2 points"; "where does this number come from".

### Testing without the key

- **The agent as the model.** Build `testkit/agent_model.py`: a local server with the same interface as the gateway that puts each request in a folder and waits for an agent's answer. The whole app runs for real, with a strong writer, for nothing. Use it for most rounds. It tests the app. It doesn't show how the default model behaves, so never report it as a live result.
- **The badly behaving model:** `testkit/bad_models.py`.
- **The other side of the pair:** a Claude agent makes the same case directly from the brief, with no meshpool code. That is the level to match or beat. The files the other agent made in the private case are the least you should reach, not the best possible.

### Spending the 20 USD

The gateway's guard keeps 0.50 back, so 19.50 can be used. M3 tags every call.

| For | USD |
|---|---|
| Baseline: two cases on today's code with the default model | 2.50 |
| Which steps need a stronger model: the same two cases with three set-ups | 4.00 |
| Retesting fixes that depend on a real model | 4.00 |
| The exam: five of the twelve cases, once, on the frozen code | 7.00 |
| Test users in the real app | 1.00 |
| Kept for a call that fails | 1.00 |

- Before a live run, the same case has to pass with the agent as the model. Don't pay to find a bug that a script can find.
- Stop a run as soon as it has shown what it was for.
- The guard counts high, about two and a half times the true cost on the last run. The gateway also sends its own spend in a response header (`x-litellm-key-spend`), and `live_run.py` prints it. Report both. The higher count decides.
- The guard lets one call through at a time, so times from live runs are longer than a customer's.
- Money left over in one row can move to another. The total can't.

## 7. The desktop experience

Someone who uses Claude or ChatGPT for finance work every day should feel at home and miss nothing. Design it from the tasks below, draw it before you build it, and keep the calm look that is there.

1. **Before the work:** the job sheet appears as a short card: the files with their limits, the decisions to be made, and the assumptions that matter. The person can change a line. The work doesn't wait for them.
2. **During the work:** progress by file and in plain words ("Building the model", "Testing the downside case"), a time that is honest, and a first result as soon as there is one. The person can add something or change course without losing work. Stop stops, and says what is kept.
3. **After it:** one card per file, in the order asked for, with its length against the limit. The answer comes first and is short.
4. **Where a number comes from:** click a figure in the reply, or in the preview of a memo or slide, and see its cell, case and source.
5. **What if:** "use 70% advance" changes the model and every file that depends on it, and shows a list of what changed, old and new. Each change can be put back.
6. **Point and ask:** choose a cell, a chart, a paragraph or a slide and say what to change. Only that changes.
7. **Previews** of Excel, Word, PowerPoint and PDF that look like the real file, open in under two seconds, and keep the place after an update.
8. **Their own files:** a folder of forty documents, a model with 30 tabs, a scan, a file that is open in Excel, a locked file, a password. Each one works or says plainly what to do.
9. **When something fails:** one sentence on what happened, what is safe, and one next step. Never "finished" over missing work, never five minutes of "Writing the answer", never three explanations of one lost connection.
10. **Long work:** closing the window, sleep, a restart and a lost connection. The work goes on from the last step, and a notice says when it's ready.

Then the faults that the study of 23 December found and the last release dropped: `docs/plan/swarm/ux/` UXFILES, UXFAIL, UXSIDEBAR, UXCOMPOSER, UXCONNECT and UXSETTINGS. The look has changed since, so check each one first. The worst ones: deleting a chat silently deletes the files it made; the first letter in a new folder is called v5; after choosing a folder, typing goes nowhere; removing a folder in Settings changes nothing; jobs cut off by a restart show no mark.

Each task is tried by two agents who didn't build it, working only from what is on the screen, one of them as an impatient finance person. They write down each moment of doubt. If a real Mac or Windows computer can be reached, run `testkit/device_check.py` there too. If not, say so in the report.

## 8. Judging

**Hard fails.** Any one of these and the case fails, however good the rest is:
- a file is missing or over its limit;
- a decision is missing, or two places disagree on it;
- a figure is wrong, invented, or different between files;
- an assumption is told as a fact, or a term of the brief is changed;
- the worst modelled case is left out beside a recommendation;
- the model has a logic fault from lane D;
- text overlaps or is cut off, a chart contradicts its title, or a file doesn't open in Office;
- something about how it was made is on the page;
- the app says it is finished when it isn't.

**Marks out of 10,** by three readers who don't know who made the files: a lender, an equity committee member and a CFO. They read the rendered pages first and the workbook second, as people do. They mark: is the answer right and useful; does the evidence prove it; would I trust the model; can I read it in the time I have; would I send it on. Then they pick one of each pair, meshpool's or the Claude agent's, and say why in one sentence. Swap left and right at random.

Judges never fix. When all three name the same weakness in two or more cases, it becomes an item with a cause.

## 9. Gates

Merge into `main` only when all of these hold on one commit, with the output saved in `docs/plan/finance/`:

1. Appendix B: 11 of 12 or better, and nothing on the good model. The 40 further faults: 36 or better.
2. Appendix C and the 100 new wordings: 95% or better.
3. `bad_models.py`: 65 of 69 or better. The 110 ordinary requests: all.
4. The twelve exam cases, with an agent as the model: no hard fail, an average of 8 or more, no case under 7, and at least half of the pairs level or won.
5. The five live exam cases: no hard fail. Report the marks as they are.
6. Every task in section 7: 8 or more from both testers.
7. The full suite, `ruff check`, `testkit/ui_lint.py`, `testkit/flags_doc.py --check` and the journeys pass.
8. Fewer `MH_` names, "Not run" refusals and compiled patterns than 795, 50 and 2,625.
9. The privacy check finds nothing.
10. The ledger's total is 19.50 USD or less.

If the exam fails, fix the cause, not the case. Then K1 and K2 write replacements for the failed cases, because the old ones are no longer unseen. If the money is gone, gate 5 can't be repeated: leave the pull request as a draft, don't merge, and say so.

After the merge, set the version, write the release notes in plain words, prepare the release as `docs/RELEASING.md` says, and stop before publishing.

## 10. The report

`docs/plan/finance/report.md`, two pages at most, for an owner who isn't an engineer:

1. What a finance user can do now that failed before.
2. The table of gates: before, after, and the evidence.
3. The exam: marks, pairs won and lost, and the most common reason for losing.
4. Which model does which job now, and what a full case costs and takes.
5. What is still worse than Claude or ChatGPT, without softening it.
6. What was not tested: real computers, live runs that didn't happen.
7. Money: the guard's count and the gateway's own figure.
8. The one command that publishes the release.

## Appendix A. The cap, first commit

`live_run.py` stops at 10 USD today, and its old ledger already holds 14.45, so without this change it refuses every call. This raises the cap to 20 and starts one new ledger for this run. It was tried on `07d36e7c6` and its tests pass.

```bash
sed -i.bak 's/^MAX_BUDGET, MARGIN = 10.0, 0.50/MAX_BUDGET, MARGIN = 20.0, 0.50/; s#/ "plan" / "look" / "live_calls.jsonl"#/ "plan" / "finance" / "live_calls.jsonl"#; s#docs/plan/look/live_calls.jsonl#docs/plan/finance/live_calls.jsonl#; s/at most 10 USD/at most 20 USD/' testkit/live_run.py
sed -i.bak 's/LR.cap_of("10") == LR.cap_of("500") == 9.5/LR.cap_of("20") == LR.cap_of("500") == 19.5/; s/"cost": 9.4995/"cost": 19.4995/' app/tests/test_live_run.py
rm -f testkit/live_run.py.bak app/tests/test_live_run.py.bak
(. testkit/swarm_env.sh; cd app && python -m pytest -q tests/test_live_run.py)
```

M3 then starts it once, in a shell without `swarm_env.sh`:

```bash
MESHPOOL_LIVE_BUDGET_USD=20 python testkit/live_run.py --port 8920      # MESHPOOL_API_KEY comes from the session's environment
```

The app under test gets `MESHPOOL_BASE_URL=http://127.0.0.1:8920/v1` and any made-up key. If `MESHPOOL_API_KEY` isn't set, don't ask for it. Run everything with agents as the model, leave the pull request as a draft, and say so in the report.

## Appendix B. Twelve planted faults

Save as `testkit/planted_faults.py` and turn it into a test. Run it from `app/` with `python ../testkit/planted_faults.py`. Today it prints `caught 3 of 12, complaints about the good model: 2`.

```python
"""One small good model of an invented company, then one fault planted in each copy. Does the end-of-turn check see it?"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")
from openpyxl import Workbook
from openpyxl.styles import Font

from meshpool_harness import office_finish as O


def base():
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in [("Item", "Unit", "Value", "Type", "Source"), ("Revenue 2026", "$m", 200, "Reported", "Annual report 2026"),
              ("Growth", "%", 0.1, "Assumption", "Management plan"), ("EBITDA margin", "%", 0.3, "Assumption", "Three-year average"),
              ("Debt", "$m", 150, "Reported", "Annual report 2026"), ("Interest rate", "%", 0.08, "Reported", "Loan agreement"),
              ("Repayment a year", "$m", 30, "Reported", "Loan agreement"), ("Capex", "$m", 15, "Assumption", "Plan"),
              ("DSCR covenant", "x", 1.2, "Assumption", "Not disclosed"), ("Rent shock", "%", 0.3, "Stress", "Case"),
              ("Prob base", "%", 0.6, "Assumption", "Judgement"), ("Prob stress", "%", 0.4, "Assumption", "Judgement"),
              ("Exit multiple", "x", 8, "Assumption", "Peers")]:
        i.append(r)
    for r in range(2, 14):
        i[f"C{r}"].font = Font(color="0000FF")
    m = wb.create_sheet("Model")
    m.append(["$m", "2026", "2027", "2028", "2029"])
    m.append(["Revenue", "=Inputs!C2", "=B2*(1+Inputs!$C$3)", "=C2*(1+Inputs!$C$3)", "=D2*(1+Inputs!$C$3)"])
    m.append(["EBITDA"] + [f"={c}2*Inputs!$C$4" for c in "BCDE"])
    m.append(["Opening debt", None, "=Inputs!C5", "=C7", "=D7"])
    m.append(["Interest", None] + [f"={c}4*Inputs!$C$6" for c in "CDE"])
    m.append(["Repayment", None] + ["=Inputs!$C$7"] * 3)
    m.append(["Closing debt", "=Inputs!C5"] + [f"={c}4-{c}6" for c in "CDE"])
    m.append(["Cash for debt service", None] + [f"={c}3-Inputs!$C$8" for c in "CDE"])
    m.append(["DSCR", None] + [f"={c}8/({c}5+{c}6)" for c in "CDE"])
    m.append(["Total EBITDA 2027-2029", "=SUM(C3:E3)"])
    s = wb.create_sheet("Scenarios")
    s.append(["Item", "Base", "Rents fall 30%"])
    s.append(["Revenue 2029", "=Model!E2", "=Model!E2*(1-Inputs!C10)"])
    s.append(["EBITDA 2029", "=B2*Inputs!C4", "=C2*Inputs!C4"])
    s.append(["Exit equity", "=B3*Inputs!C13-Model!E7", "=C3*Inputs!C13-Model!E7"])
    s.append(["Probability", "=Inputs!C11", "=Inputs!C12"])
    s.append(["Weighted exit equity", "=SUMPRODUCT(B4:C4,B5:C5)"])
    k = wb.create_sheet("Checks")
    k.append(["Check", "Result"])
    k.append(["Debt rolls forward", "=ABS(Model!E7-(Inputs!C5-3*Inputs!C7))<0.01"])
    k.append(["Probabilities sum to 1", "=ABS(SUM(Scenarios!B5:C5)-1)<0.0001"])
    return wb


def put(*cells):
    def plant(wb):
        for sheet, ref, value in cells:
            wb[sheet][ref] = value
    return plant


# name: (what is planted, the words a finding must have to count as caught)
FAULTS = {
    "good model": (put(), ()),
    "case says rents fall 30%, revenue does not": (put(("Scenarios", "C2", "=Model!E2")), ("Scenarios!C2", "Rents fall")),
    "total leaves out the last year": (put(("Model", "B10", "=SUM(C3:D3)")), ("Model!B10", "Total EBITDA")),
    "typed number in a formula row": (put(("Model", "D2", 251)), ("251", "D2")),
    "interest on the opening debt for ever": (put(*[("Model", f"{c}5", "=Inputs!$C$5*Inputs!$C$6") for c in "CDE"]), ("Interest", "Model!C5", "Model!D5")),
    "checks that can never fail": (put(("Checks", "B2", "=Inputs!C5-Inputs!C5=0"), ("Checks", "B3", "=TRUE")), ("never fail", "itself")),
    "a ratio subtracted as if it were debt": (put(("Scenarios", "C4", "=C3*Inputs!C13-Model!D9")), ("Scenarios!C4", "DSCR")),
    "debt typed in dollars in a model in millions": (put(("Inputs", "C5", 150000000)), ("Inputs!C5", "scale", "unit")),
    "capex added in one year": (put(("Model", "D8", "=D3+Inputs!$C$8")), ("D8", "Capex")),
    "probabilities sum to 110%": (put(("Inputs", "C12", 0.5), ("Checks", "B3", "=TRUE")), ("robabilit",)),
    "IRRs averaged by probability": (put(("Scenarios", "A7", "IRR"), ("Scenarios", "B7", 0.2), ("Scenarios", "C7", -0.4), ("Scenarios", "A8", "Probability-weighted IRR"),
                                         ("Scenarios", "B8", "=SUMPRODUCT(B7:C7,B5:C5)")), ("average", "weighted IRR", "B8")),
    "input solved backwards to hit an answer": (put(("Inputs", "C3", 0.0874312)), ("Inputs!C3", "solved", "Growth")),
    "an earlier default recovers more": (put(("Scenarios", "A7", "Recovery if default in 2027"), ("Scenarios", "B7", "=0.98"),
                                             ("Scenarios", "A8", "Recovery if default in 2028"), ("Scenarios", "B8", "=0.94")), ("earlier", "later")),
}

if __name__ == "__main__":
    root = Path(tempfile.mkdtemp())
    for n, (plant, _) in enumerate(FAULTS.values()):
        wb = base()
        plant(wb)
        wb.save(root / f"Model_{n:02d}.xlsx")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "calc"),
                    *map(str, sorted(root.glob("*.xlsx")))], capture_output=True, check=True)
    caught, noise, good = 0, 0, set()
    for n, (name, (_, words)) in enumerate(FAULTS.items()):
        r = O.check_file(root / "calc", f"Model_{n:02d}.xlsx", render=False, request="Build a three-year model with a downside case for Northfield Cold Storage")
        said = [x["message"] for x in r["fails"] if x["scope"] == "content"]
        if not n:
            good, noise = set(said), len(said)
            print("good model:", said or "nothing, as it should be")
            continue
        said = [x for x in said if x not in good]                  # what is said of the good model too is no catch
        hit = any(w in x for x in said for w in words)
        caught += hit
        print("caught" if hit else "MISSED", "|", name)
    print(f"caught {caught} of {len(FAULTS) - 1}, complaints about the good model: {noise}")
```

## Appendix C. Ways people give a limit or ask for a decision

Save as `testkit/ways_to_ask.py` and turn it into a test. Run it from `app/`. Today it prints `lengths missed 19 of 32` and `decisions missed 9 of 11`. These are examples of the cause. Don't add them to a word list.

```python
import sys

sys.path.insert(0, ".")
from engines.review import asks as K
from engines.review import together as T

LENGTHS = [
    ("Make a one-pager on Acme for the IC", "document", 1), ("Prepare a 1-pager", "document", 1), ("one page memo please", "document", 1),
    ("IC memo, 4pp max", "document", 4), ("Memo: 2 pp.", "document", 2), ("memo should fit on two sides of A4", "document", 2),
    ("a teaser of 2 pages", "document", 2), ("a 3-page CIM summary", "document", 3), ("a two-page tear sheet", "document", 2),
    ("a 5-slide pitch book", "deck", 5), ("pitchbook of no more than 10 pages", "deck", 10), ("a 10 page IC deck", "deck", 10),
    ("single slide summarising the deal", "deck", 1), ("just one slide", "deck", 1), ("a slide on the valuation", "deck", 1),
    ("Keep the deck to 6", "deck", 6), ("6 slides tops", "deck", 6), ("half a page summary", "document", None),
    ("Board paper (maximum length: 3 pages including appendices)", "document", 3), ("Please limit your response to 500 words", "document", 500),
    ("Memo \u2013 two (2) pages", "document", 2), ("2 page (max) investment memorandum", "document", 2), ("Deck: 5 slides + appendix", "deck", 5),
    ("5 slides excluding cover", "deck", 5), ("Deliverable 1: Model. Deliverable 2: 2-page memo. Deliverable 3: 5-page PowerPoint", "deck", 5),
    ("\u0645\u0630\u0643\u0631\u0629 \u0645\u0646 \u0635\u0641\u062d\u062a\u064a\u0646", "document", 2), ("\u0634\u0631\u064a\u062d\u062a\u064a\u0646 \u0641\u0642\u0637", "deck", 2),
    ("une note de deux pages", "document", 2), ("it says max 2 slides", "deck", 2), ("2 slides max!!", "deck", 2),
    ("cut it to 2 pages", "document", 2), ("make it shorter, 2 pages", "document", 2),      # said about a memo made earlier in the chat
]
DECISIONS = [
    "Buy / Hold / Pass on the equity investment", "Should we participate in the loan?", "Recommend whether IC should approve the acquisition",
    "Give a go/no-go on the bond", "Invest or pass?", "Your lending decision", "Rate the stock (Buy, Hold or Sell)", "Do we tender into the offer?",
    "Recommend an approve or decline decision for the credit line", "Which of the two bids should we accept?",
    "Conclude with an Overweight / Neutral / Underweight rating on the shares",
]

if __name__ == "__main__":
    miss = 0
    for text, kind, want in LENGTHS:
        got = next((a.n for a in K.read(text) if a.kind == kind and a.n), None)
        if got != want:
            miss += 1
            print(f"MISSED | {text} | want {want}, got {got}")
    lost = [d for d in DECISIONS if not T.decisions("Latest message:\n" + d)]
    print(*[f"MISSED | {d}" for d in lost], sep="\n")
    print(f"lengths missed {miss} of {len(LENGTHS)}")
    print(f"decisions missed {len(lost)} of {len(DECISIONS)}")
```

Added by the owner under the brief: not only private credit but any finance professional.
