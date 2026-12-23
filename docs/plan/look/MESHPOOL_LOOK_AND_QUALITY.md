# meshpool desktop: great answers, low cost, and a far better look

You lead a second team of agents on `hamzaziada4422/meshpool-harness`, the meshpool desktop app. A first swarm is already fixing bugs, missing features and decks on `swarm/integration`. Your job is different:

1. **Whatever someone asks for, it gets done very well, fast and at low cost.**
2. **The app looks and feels far better.** You design it in Claude Design first, then build it.
3. **Independent reviewers use the real app and send work back until it is good.** Nobody approves their own work.

Read this whole file before you start. Then read `docs/plan/swarm/board.md`, `docs/plan/swarm/decisions.md` and `docs/plan/swarm/ux/README.md` on `swarm/integration`.

## 1. What done means

1. On the ask set (section 4.6), quality is equal or better than today on every kind of ask, and better overall in at least 65% of blind pairs. No kind of ask gets worse.
2. Cost and time meet the limits in section 4.2.
3. Any request in the ask set ends in one of three ways: done, done with one honest line about what is missing, or one short question that really has to be asked. "I can't" with nothing attempted counts as a failure.
4. Every screen in section 5.4 is redesigned, built, and passes the review panel in section 6: average 8.5 out of 10, no score under 7, and new preferred over old in at least 80% of blind pairs.
5. First-time users in the review finish at least 95% of the test tasks without help.
6. The full test suite passes. One branch, one draft pull request, before and after pictures. Nothing merged to `main`, nothing released.

## 2. Rules for every agent

1. **Never ask the owner questions and never wait.** Take the safest sensible choice and write it in `docs/plan/look/decisions.md`.
2. **Measure, change, measure again.** A change without a before and after number or picture is not finished.
3. **Cheaper never means worse.** If a saving lowers quality on any kind of ask, it is reverted.
4. **No new special cases.** The app has over 550 `MH_` settings. End with fewer than you started with. If you replace a path, delete the old one.
5. **Safety stays.** Asking before deletes, before leaving the folder, before going online and before installs does not change, and neither do the file checks.
6. **Paid model calls** only when `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are both set, never past that amount, each one logged.
7. **Original design.** Match what Claude and ChatGPT can do. Do not copy their layout, icons, wording or colours.
8. **Words people see:** "meshpool" in lower case, sentence case, plain short words, no em dashes, no all caps. Text lives in `app/meshpool_harness/ui/strings/en.json` and `ar.json`.
9. **Git.** Small commits with `[skip ci]`. Never force push, never `git reset --hard`, `git checkout -- .`, `git clean -fd` or `git stash drop`. Never delete or skip a test to get green.
10. **Look at it.** A screen is done when an agent has opened its picture at full size, in light and dark.

## 3. Working beside the first swarm

```bash
git fetch origin
git switch -c design/integration origin/swarm/integration
git push -u origin design/integration
```

Set `{"worktree": {"baseRef": "head"}, "workflowSizeGuideline": "unrestricted"}` in `.claude/settings.local.json` and do not commit it. Without it, agents start from `main`, which is the wrong code. Merge `origin/swarm/integration` into yours every two hours and before every screen you build.

Never push to `swarm/integration`. Read its board at each merge. It owns:

- the 14 behaviour items `UXALLOW` to `UXCOMPOSER` in `docs/plan/swarm/ux/`. They fix what the interface does. You change how it looks and is laid out;
- `INTENT` (understanding the ask with any model), `CORRECT` (right answers, no false alarms), `EDITS`, all deck items, Excel and Word.

If your work needs the same function as one of those, take that item's branch as your starting point, keep its behaviour and its tests, and note it in the decisions page. Do not write a second version of it.

**Order matters.** Designing needs almost no computer, so start it at once. Build a screen only when its behaviour item is merged. If the item has not moved for three hours, build on its branch.

| Screen | Wait for |
|---|---|
| Message box, model and permission controls | UXCOMPOSER, UXATTACH |
| Reply, steps, receipt | UXREPLY, UXSTEPS, UXFAIL |
| Permission and question cards | UXALLOW, UXCARD |
| File cards, preview | UXFILES, UXPREVIEW |
| Sidebar, projects | UXSIDEBAR |
| Settings | UXSETTINGS |
| Connect screens | UXCONNECT |
| Arabic pass, always last | UXARABIC |

Run anything heavy (more than one test file, a render, the app) through `testkit/heavy.sh`. Run as many agents as the machine takes, which is about two per CPU core.

## 4. Part A: every request done very well, fast and cheap

### 4.1 What was measured on 23 December (`8f988d45a`, scripted model)

Simple chat is already good: one model call, about 3,400 tokens of instructions and tools, and almost no waiting added by the app. **Do not add anything to that path.** The waste and the quality problems are in ordinary office work.

| Finding | Evidence |
|---|---|
| "Write a one page memo about moving the office" takes **9 model calls** | 4 by the main model, 2 by a proofreader, 1 by a "managing director in the investment banking division of a bulge-bracket bank", 2 by a second reviewer |
| That banker reviews every Excel, Word and PowerPoint file by default, whatever it is for | `MH_MD_SUPERVISE=1`, `engines/review/maker_md.py`, called from `office_finish.py:377`. Its standard is "what a client of an investment bank would accept". A school letter and an office memo get the same reader |
| One mention of a document takes the tool list from 14 tools (about 2,200 tokens) to **51 tools (about 7,700 tokens)** on every call, and it stays there. "What is 12 times 9" later in that chat still carries all 51 | `office_on`, set in `agent/core.py` near line 5356 and never cleared |
| Changing one date in that memo takes 3 calls with all 51 tools | same |
| Everyone is told "**You are a coding agent** running in Meshpool on the user's computer", with rules about git worktrees and patches, even in a Chat about a memo | `defaults/engines/codex/prompt-core.md:9`, and the other prompt files in that folder |
| The instructions fight each other: write office files yourself with python-docx, then use `make_document`; "be very concise, plain text", then "this person is not a developer" | the same prompt files, and the notes in `agent/core.py` (python-docx near line 162) |
| One model, `deepseek-v4.1-flash`, does everything from "hi" to a board paper | `MH_MODEL` |

The scripted model may cause an extra round or two, so measure again before you change anything. The repository's own research says the same as these numbers: cost comes from the number of calls and the fixed text sent on each one, and extra reviewer agents belong off the normal path (`docs/design/cost-research.md`, `docs/design/lean-core.md`). That lesson was applied to Code chats. Apply it to office work.

### 4.2 Limits per kind of ask

Calls include every reviewer. Time is what the app adds on top of the model.

| Kind of ask | Model calls | Fixed text per call | First visible sign of work |
|---|---|---|---|
| Question, rewrite, translation | 1 | no more than today | first word as soon as the model sends it |
| Small file job: zip, rename, convert, invite, chart | 2 to 3 | under 4,000 tokens | under 1 second |
| Short document: memo, letter, one page | 3 or fewer | under 5,000 tokens | under 1 second, first draft visible while it is written |
| Small change to a file made earlier | 2 or fewer | under 4,000 tokens | under 1 second |
| Workbook, long report, deck | 40% fewer than today | half of today | a plan in under 2 seconds, then each part as it is finished |

These are targets, not a reason to cut quality. If a kind of ask cannot meet its limit at equal quality, keep the quality, and write down the number you reached and why.

### 4.3 The work

**Q1. Instructions for people, not coders.** Write one short set of instructions for Chat (under 1,000 tokens), separate from Code. It says who meshpool is, that the reader is usually not a developer, how to decide between an answer and a file, to do the whole request, to state an assumption in one line instead of asking, to give the result first, and to never claim something it did not check. Remove every contradiction. Keep Code instructions as they are, with their benchmark.

**Q2. The right tools, not all of them.** Pick tools for the job in front of it: a memo needs the document tool and the edit tool, not deck, market data and comps tools. Keep one small lookup tool so the model can fetch any other tool when it needs it, so nothing becomes impossible. Put the tools in a fixed order at the end of the fixed text so providers can reuse their cache, and let the set go back down when the chat moves on, at a point where the cache is lost anyway.

**Q3. Reviews that fit the job.** Free checks written in code run every time: the file opens, totals add up, no placeholder text, names and numbers match the request. A model review runs only when the stakes or the size call for it: money, legal, a board, a client, more than about three pages, or the user asks. One reviewer per file, given one combined checklist, never three in a row. The reviewer is **the person who will really read it**: a parent for a school letter, a landlord for a rent email, an investment committee for a deal paper. The banker stays for banking work only.

**Q4. The right model for each step.** Use the routing code that exists (`app/meshpool_harness/hrouter/`, `core/modelcaps.py`). Start on the cheap model. Move up only when a check fails or the job is clearly hard. Never move silently past the user's own model choice, and show the model and the cost in the receipt.

**Q5. Feels fast.** Show the first sign of work at once. Stream text and documents as they are written. Run independent steps together. Do not repeat a file read or a render that has not changed. Prepare slow things (LibreOffice, the browser) when the user starts typing an office request, not after they send it.

**Q6. Writing that is worth sending.** The default draft should need no editing. Bank 60 common pieces (emails, letters, memos, summaries, CVs, plans, speeches, posts, in English and Arabic). Judge them blind against drafts you write yourself with full effort. Fix the instructions, not the single example. Watch for filler, stiff openings, headings nobody needs, and lists where a paragraph reads better.

**Q7. Gets better at each person.** Use what the app already knows from memory, past files and corrections: tone, language, currency, company name, logo, template. If someone has fixed the same thing twice, it is right the third time. Show what was used and let them switch it off.

**Q8. Whatever people want.** When there is no built-in way, work down this list before giving up:

1. a built-in tool or skill;
2. write a small program and run it in the sandbox;
3. a well-known package, asking before the install;
4. a connected app, or offer to connect it;
5. the browser;
6. the closest useful result, with one line on what is missing and what would unlock it.

Only things that are harmful, or that the computer truly cannot do, get a no, and that no comes with the nearest thing it can do. Remove the phrases and refusals that end a job early. If a new way works, save it so the next request is quick (`save_tool`, skills).

### 4.4 What a finished answer looks like

The result first. The file as a card with a real picture of it. One line about any assumption. One useful next step, only if there is one. No list of steps taken, no praise for the question, no promise of work that was not done.

### 4.5 Keep it from sliding back

Add `testkit/ask_budget.py`: it runs one ask of each kind on the scripted model and fails if calls or fixed text go over the limit. Add it to `testkit/run_all.sh`. It is the only new check this part needs.

### 4.6 The ask set and the judging

Start from the swarm's ask bank if it is merged. Bring it to 300 asks: 60 questions and rewrites, 60 small file jobs, 60 documents, 40 workbooks, 20 decks, 60 odd ones nobody planned for. Write them the way people type: short, with typing mistakes, half in English, some in Arabic, some with a file and no explanation. Include follow-ups ("shorter", "no the other one", "do it again but for March").

Run each ask before and after. Three judges who do not know which is which score: did it do what was asked, is it right, would I send it as it is, did it feel quick. Add calls, tokens, dollars and seconds next to each score. Without a live key, measure calls, tokens and time on the scripted model, act as the model yourself for the writing in Q6, and say in the report that live quality was not measured.

## 5. Part B: the look, designed in Claude Design

### 5.1 What is wrong today

The code is tidy: one token file (`app/meshpool_harness/ui/brand/tokens.css`), 14 colours, one type family, and the lint passes. The design is the problem. It is correct and lifeless, and it hides what the app can do.

| Where | What is wrong |
|---|---|
| Whole app | Nearly all text is 12 to 14 px in two close weights, so nothing leads the eye. Grey on grey. The brand blue is almost only in small dots, and the main buttons are black. |
| Home | A logo, "New chat", a small box and two adverts for connecting Outlook and Office. Nothing shows what meshpool can make, or brings back yesterday's work. A black Connect button is the heaviest thing on the page. |
| Message box | The model, permission, "Answers can be wrong", chat cost and today's cost float under the box in two rows with different edges. |
| End of a reply | Up to eight separate bits in different styles: steps, icons, files changed, a warning, cards, an Office advert, time and cost, a suggestion. The result does not stand out. |
| File cards | The Word card shows a "W" on grey, the PDF card next to it shows an almost blank sliver, and their heights and buttons differ. People should see their document. |
| Artifacts | Grey tiles and four lines of details each. A web page shows as a globe, not as the page. |
| Projects | Identical grey cards with a folder name and nothing about what is inside. |
| Recap | A wall of file names with folder codes and no pictures. |
| Plugins | Every bundle has the same icon in a different pastel. The same icon also stands for Projects and for Office. One is named "Everything Claude Code (ECC)", which means nothing to an office worker. |
| Memory, Scheduled | An empty dashed box in an empty page. No example of what it could do for you. |
| Sidebar | One long list of cut-off names, no days, a blue dot on nearly every row. |
| Settings | A menu inside a menu inside a window, with Save on the left. |
| Dark mode | Flat near-black. Panels, cards and page run into each other. |

These come from a test profile full of test chats. Take your own pictures with a realistic one first (section 5.3).

### 5.2 Direction

The token file says what meshpool is: "exact, calm, accountable. A tidy desk of real files with a work log beside it." Keep that idea and finally show it. **The user's files are the most beautiful thing on the screen.** Everything else steps back. Clear size steps between what matters and what does not. Blue for the one main action. Real page pictures instead of icons. Warmth and depth without decoration. Small, quick movement that explains what changed, off when the system asks for less motion.

Avoid the look of generated interfaces: purple gradients, glows, glass, emoji as icons, rounded cards inside rounded cards, a centred greeting over four suggestion boxes, an uppercase label above every heading, short coloured lines beside titles.

IBM Plex, the blue and the token names may change if a direction is clearly better and contrast stays at 4.5 to 1 or more. The logo does not change.

### 5.3 How to use Claude Design

1. **Make a realistic profile.** A consultant with three weeks of work: 40 named chats, four projects, 60 real files of every type, two connected apps, two scheduled tasks, one job running, one failed. Script it as `testkit/look_profile.py` and use it for every picture.
2. **Take pictures** of every screen in section 5.4: light and dark, 1440 and 760 wide, English and Arabic. Save to `docs/plan/look/before/`.
3. **Write the brief** in `docs/plan/look/brief.md`, one page: who uses it, what they come to do, sections 5.1 and 5.2, the tokens, the pictures, and real text and file names. No filler text on any artboard.
4. **Run `/design` with that brief.** It publishes a canvas of editable artboards as a Claude Design artifact. If you cannot run the command yourself, create an artifact from the Claude Design template. One agent, the design lead, publishes. The others hand their work to it.
5. **Three directions that truly differ**, not three colours of one layout. Each shows the same five moments: home, a chat with a finished memo, a permission card, artifacts, and the same chat in dark.
6. **The panel in section 6 picks one blind** and writes what to take from the other two. The design lead merges them.
7. **Draw every screen and state** in the winning direction, one canvas per area. The panel reviews the canvas before any code is written. Fixing a drawing is cheap. Fixing code is not.
8. **Record the system.** Publish tokens, type, spacing, icons and components as a Design System artifact, and write the same values to `ui/brand/tokens.css`. The code is the source of truth. `/design-sync` is for React libraries and this interface is plain JavaScript, so do not use it.
9. **Read the owner's comments** on the canvases at each merge and act on them first. Put the links at the top of `docs/plan/look/README.md`.

If this session cannot publish artifacts, say so in the decisions page, make the same artboards as one HTML file per area in `docs/plan/look/boards/`, and carry on.

### 5.4 The screens

| Id | Area | What it has to do |
|---|---|---|
| V1 | Home | Say in one look what meshpool can do. A generous message box, work to pick up again with real pictures, a few starting points based on this person's files and apps. First run differs from day 30. Offers to connect apps only when they would help the task. |
| V2 | Message box | One calm object. Attach, model, permission and send are inside it and line up. Attachments show as pictures. Cost has one quiet place. Keep the cost total, the owner asked for it. |
| V3 | Reply and steps | Text that is a pleasure to read: line length, spacing, tables, code, maths, quotes. Work in progress says what is happening in plain words. When it is done, the steps fold to one line. |
| V4 | Finished file | One card design for every type, with a real first page, name, what it is, and Open. Several files read as one set. Everything else at the end of a reply fits in one quiet row. |
| V5 | Preview beside the chat | A real viewer: pages, sheets, slides, web pages, compare versions, point at something and ask for a change. |
| V6 | Permission and question cards | What it wants to do, to which file, and what happens next, understood in three seconds. The safe choice is easy to find. |
| V7 | Artifacts and Recap | A gallery of real pictures, grouped by time and project, with quick search. Recap becomes a page someone would want to read. |
| V8 | Sidebar and Projects | Days, pinned work, running jobs. A dot only for something new. A project page shows its files, chats, instructions and people. |
| V9 | Settings, Plugins, Connect | One level of menu. Search. Plain names, an icon for each, what it lets you do. |
| V10 | Memory, Scheduled, empty and error states | Every empty page shows an example that works with one click. Every error says what happened, that work is safe, and what to do. |
| V11 | First run | From install to a first useful file in under two minutes, without reading. |
| V12 | Code, quick window, Office panel, tray | The same system, so it feels like one product. |
| V13 | Dark, narrow, large text, keyboard, screen reader, Arabic | Designed, not converted. Dark has three clear levels of depth. |
| V14 | Icons and movement | One icon set with one meaning per icon. Projects, bundles and Office stop sharing one. |

### 5.5 Building it

- Tokens first, in one commit, then shared parts (button, card, field, menu, row, file card, empty state), then one screen per branch.
- Two agents never edit the same function at once. `ui/app.js`, `app.css` and `shell.css` are shared with the first swarm: small commits, merged the same day.
- Replace old rules, do not stack new ones on top. The interface must stay under the size in `testkit/ui_budget.json` (62 KB are left today). Loaded fonts and images count.
- Real page pictures come from the render the app already makes when it checks a file. Do not render twice.
- After each screen: the ui lint, the interface tests, pictures in every mode, and a side by side with its artboard. A visible difference is fixed or explained.
- No slower than before: time to a usable window, typing delay in a long chat, scrolling 500 messages.

## 6. Part C: the reviewers

Six reviewers who build nothing. They use the running app, not the code, and not the maker's explanation.

| Id | Reviewer | Looks for |
|---|---|---|
| R1 | Office worker on day one, no training | Can I tell what this does? Did I get my file? Where did I stop? |
| R2 | Consultant who uses it all day | Speed, long chats, keyboard, finding last week's file |
| R3 | Senior product designer | Hierarchy, spacing, type, consistency, match with the artboard, anything that looks generated |
| R4 | Finance manager in Riyadh, works in Arabic | Right to left, numbers, dates, mixed text, wording that sounds native |
| R5 | Person using keyboard and screen reader, low vision | WCAG 2.2 AA, focus, contrast, 200% text |
| R6 | Head of IT at a bank | Is it clear what it reads, sends and costs? Would I trust it with client files? |

**How a review runs.** For each area the reviewer gets tasks, not instructions: "get this contract into two pages for my boss", "find the budget from last week and change March", "stop it, that is the wrong file". They record whether they finished, seconds, clicks, wrong turns, and the exact moment they hesitated. Then they score 1 to 10: clear, quick, trustworthy, good looking, and "would I choose this over what I use now". Every score under 9 names the screen, the reason and what would fix it.

**The loop.** Drawings are reviewed first, then the built screen, then the full journey across screens. Findings go back to the maker. A different agent checks the fix. A screen passes with an average of 8.5, no score under 7 and no failed task. After three rounds without passing, throw the design away and draw a new one. Do not keep polishing a weak idea.

**Blind pairs.** Show old and new without labels, in random order, to at least three fresh agents each time.

**R0, the sceptic**, reads each claim of "better", "faster" or "cheaper" and tries to prove it wrong with the same data. A claim that fails is removed from the report.

## 7. Team and order

| Agents | Work |
|---|---|
| Lead | Board, merges, decisions. The only one who edits `docs/plan/look/board.md` |
| D0 | Design lead: brief, canvases, system, final say on consistency |
| D1 to D3 | One direction each, then two or three areas each through to working code |
| D4, D5 | Interface builders: shared parts, dark, narrow, Arabic, movement |
| A1 | Q1 and Q6, instructions and writing |
| A2 | Q2 and Q5, tools and speed |
| A3 | Q3, reviews |
| A4 | Q4 and Q7, models and personal settings |
| A5 | Q8, odd requests |
| M1 | Ask set, measurements, `ask_budget.py`, realistic profile |
| R0 to R6 | Reviewers |

1. **Baseline:** measurements, ask set, pictures. Nothing changes before this is saved.
2. **Together:** three directions in Claude Design, and Q1 to Q3, which have the largest effect.
3. **Pick the direction.** Draw every screen. Q4 to Q8.
4. **Build** tokens, shared parts, then V1 to V4, which everyone sees every day, then the rest.
5. **Review loop** on every area. Arabic pass. Whole journeys.
6. **Gate and report.**

If time or usage runs short, finish V1 to V4 and Q1 to Q3 completely instead of everything halfway. A half-changed look is worse than the old one: a screen that has not passed stays as it was.

## 8. Gate

- Full test suite, journeys and ui lint on the final commit, after a last merge of `swarm/integration`.
- `ask_budget.py` passes. The ask set shows no kind of ask worse than before.
- Every screen passed its review, with scores and pictures saved.
- Number of `MH_` settings lower than at the start.
- A fresh agent installs the build, does ten tasks it has not seen, and finds nothing broken.

Then open one draft pull request from `design/integration` into `swarm/integration`, or into the branch it was merged to. Do not merge it.

Write `docs/plan/look/REPORT.md`, two pages: the Claude Design links, before and after pictures of the main screens, a table of calls, tokens, dollars and seconds before and after per kind of ask, quality scores, what did not pass and why, and what needs the owner. Plain words, real numbers, no praise.
