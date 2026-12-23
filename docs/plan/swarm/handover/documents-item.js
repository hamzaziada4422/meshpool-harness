export const meta = {
  name: 'docs-item',
  description: 'Finish one item of the documents and decks list: fix, attack, merge',
  phases: [{ title: 'Reproduce' }, { title: 'Fix' }, { title: 'Attack' }, { title: 'Merge' }],
}
const S = '/tmp/mp-swarm', BASE = args.base, MAIN = '/home/user/meshpool-harness'
const str = { type: 'string' }, bool = { type: 'boolean' }, arr = { type: 'array', items: str }
const obj = (properties, required) => ({ type: 'object', properties, required: required || Object.keys(properties) })
const R = obj({ reproduced: bool, evidence: str, root_cause: str, failing_tests: arr, defects: arr, notes: str })
const F = obj({ done: bool, summary: str, tests: { type: 'array', items: str, description: 'test files to run at merge, paths under app/, at most about 3 minutes in all' }, left_open: arr, requests_to_other_owners: arr, new_defects_found: arr })
const A = obj({ blockers: { type: 'array', items: obj({ what: str, how_to_see_it: str }) }, minor: arr, what_you_ran: arr, extra_tests: arr })
const M = obj({ merged: bool, commit: str, tests_run: str, problem: str })

const base = (it, lane) => `You are one agent of a swarm improving the meshpool desktop app. Nobody is watching and you must never ask a question: take the safest sensible choice and note it in your result.
The brief is ${MAIN}/docs/plan/swarm/brief.md. Read section 2 (rules for every agent) and the parts about your item before anything else.

Item ${it.id}, owner ${lane.owner}: ${it.task}${it.extra ? '\n' + it.extra : ''}

Working rules on this machine:
- Your worktree is ${S}/wt/${it.id} on branch swarm/${it.id}. If it is missing, run: SWARM_BASE=${BASE} ${S}/bin/item new ${it.id}. Work only there. Never edit, switch or commit in ${MAIN} itself, never touch another agent's worktree, never push (only the merge step's script pushes).
- First check: git merge-base --is-ancestor 73fb768e HEAD || stop and report it.
- In EVERY shell command that runs Python or the app, first: cd ${S}/wt/${it.id} && . testkit/swarm_env.sh   (shared Python; it also blocks all paid model calls, which are forbidden in this run. Never unset it, never call a real model or outside service).
- 4 cores are shared by about 4 agents. Any pytest run of more than one file, any deck render and any app start goes through testkit/heavy.sh. Pick the tests that matter instead of running everything; the full suite is run by someone else. Give long commands a timeout, or run them in the background. Split a slow run into parts.
- The file format schemas are installed; if your worktree lacks app/engines/forge/schemas/ooxml/pml.xsd copy that folder from ${MAIN}. There is no Excel, Word or PowerPoint here: LibreOffice only.
- If you start the app or a server, use ports ${20000 + 10 * it.n} to ${20009 + 10 * it.n} and stop exactly what you started, by process id. No pkill by name.
- Never: git reset --hard, git checkout -- ., git clean, git stash, force push. Commit small, on your branch, message in plain words ending "[skip ci]" in the subject, then a blank line and these two trailers:
Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
Claude-Session: ${args.session}
- Temporary files go in ${S}/tmp/${it.id}, not in the repository. No pictures or decks in git.
- Do not add an MH_ setting or a new rule that refuses the model's calls. Removing or narrowing one is welcome. If you remove a setting, run python testkit/flags_doc.py to update its page.
- Interface text goes in ui/strings/en.json and ar.json. Lower-case "meshpool", sentence case, plain words, no em dashes.
- If a script budget (testkit/ui_budget.json) grows on purpose: python testkit/ui_lint.py --update.
- Prefer a new small module over growing a file of thousands of lines. Match the code around you.
- The user's experience is the most important thing in this run. For anything a person sees: look at it in the running app at 1280x800 and in a small window, in English and in Arabic, light and dark, by mouse and by keyboard, as pictures opened with the Read tool. Simpler beats more. Nothing may jump, flicker or steal the focus.
- The brief's line numbers are from commit 73fb768e and may have moved.`
const deck = it => !it.deck ? '' : `
This is a deck item. Pictures decide:
- Baseline pictures of the 12 reference decks at the start of the run: ${S}/base/decks/<deck>/page_NN.png. Render yours with: cd app && ../testkit/heavy.sh python ../testkit/forge_kb_eval.py OUT --split all (about 3 minutes; --split dev is 5 or so decks, run it in the background). Then ${S}/bin/deckdiff ${S}/base/decks OUT lists the changed slides and writes before/after pictures. Other agents' merged work also shows up as change against the baseline, so make your own "before" render from your branch point if you need an exact comparison.
- For slides that the 12 decks do not have, write your own slide JSON with real content (varied subjects, 3 to 8 items, long and short text, Arabic too) and render it the way forge_kb_eval.py does.
- Open every changed slide at full size with the Read tool before you call it good. A correct program and an ugly slide is a failure.
- Fix the cause in the engine, never one slide, and never write a rule that names a test deck's words. Everything stays native and editable. Do not slow the build by more than 10%.
- Do not open docs/plan/swarm/secret* or ${S}/secret: those briefs are kept for the final judging.`

const rep = (it, l) => agent(`${base(it, l)}${deck(it)}

YOUR STEP: REPRODUCE. Show the defect on this code by running it, find the root cause, and write the failing tests (commit them on the branch; the tests must fail now for the right reason). ${it.deck ? 'For a kind of page: first draw about 20 varied examples, look at every one at full size, and list each defect with where it is. Write failing tests for those a program can see.' : 'Cover the class of fault, not only the one example.'} Do not fix it. If you cannot show it in about 20 minutes of work, say reproduced=false with what you tried. evidence and root_cause must be specific: commands, outputs, file:line. defects lists each separate thing to fix.`, { label: `repro:${it.id}`, phase: 'Reproduce', schema: R })
const fix = (it, l, r, issues) => agent(`${base(it, l)}${deck(it)}

YOUR STEP: ${issues ? 'FIX AGAIN. A reviewer broke the fix that is on the branch. Solve each of these at the cause, with a test for each, or show with evidence that it is wrong:\n' + JSON.stringify(issues, null, 1) : it.known ? 'FIX. An earlier session reproduced this and committed failing tests, in some cases with part of the fix or a last commit of unfinished work that was never tested. Read git log, git diff ' + BASE + '...HEAD and git status first, run the tests to see where it stands, and go on from there; do not start again.' : 'FIX. Another agent reproduced it and committed failing tests on the branch.'}
What the reproducer found:
${JSON.stringify(r, null, 1)}

Fix the cause. Run the failing tests until they pass, then the nearby tests. A test that describes the old wrong behaviour is rewritten, with one line in the commit that says why; never delete or skip a test to get green. Commit everything (git status must be clean). Try your own fix as a user would before you finish. In tests, name the test files to run before the merge.`, { label: `${issues ? 'refix' : 'fix'}:${it.id}`, phase: 'Fix', schema: F })
const attack = (it, l, f, prev) => agent(`${base(it, l)}${deck(it)}

YOUR STEP: ATTACK. You are an independent reviewer. The change is on the branch: git diff ${BASE}...swarm/${it.id}. Try to break it by running things, not only by reading: other wordings, Arabic, other file types, two chats at once, Windows paths, an empty folder, a huge file, whatever fits this item. Check that the item in the brief is truly solved for the general case, that nothing that worked before is worse, and that the tests would fail without the change. ${it.deck ? 'Render before and after, open every changed slide at full size, and judge as a consulting partner, a designer and a CFO would: any slide that got worse, and any wrong or contradicting number, is a blocker. ' : ''}${prev ? 'An earlier review found these; check first that each is solved: ' + JSON.stringify(prev) : ''}
Do not change product code. You may commit extra tests that pass. blockers: only real defects you saw happen, each with the exact way to see it: a wrong result, a regression, lost work, a safety hole, or the item not being solved. Taste and small things go in minor, and so does anything that was already so before this change and is not what the item asks for, or a rare case that is no worse than before: it is collected and fixed later, and must not hold back a clear improvement. A safety hole, lost work, a regression or a defect named in the item that still happens is always a blocker. An empty blockers list means it may be merged.
The fixer's list of test files and of what is left open: ${JSON.stringify({ tests: f.tests, left_open: f.left_open })}`, { label: `attack:${it.id}`, phase: 'Attack', schema: A })

let gate = Promise.resolve()
const locked = fn => { const p = gate.then(fn, fn); gate = p.catch(() => null); return p }
const merge = (it, l, f, a) => locked(() => agent(`${base(it, l)}

YOUR STEP: MERGE. You are the merge captain. The change is reviewed. Your shell for this must NOT have sourced testkit/swarm_env.sh (it cuts the proxy that git push needs; the script sources it by itself for the tests). Run: export SWARM_BASE=${BASE}; ${S}/bin/item merge ${it.id} TEST_FILES (paths under app/, for example tests/test_x.py). It rebases onto ${BASE}, runs ruff, ui_lint, the flags page check and the tests, then fast-forwards ${BASE} and pushes it. It can take up to 9 minutes: use a 600000 ms timeout, or the background.
Test files: ${JSON.stringify([...(f.tests || []), ...((a && a.extra_tests) || [])])} plus tests that touch the changed files (git diff --name-only ${BASE}...swarm/${it.id}; grep app/tests for the changed function names), about 5 minutes of tests at most.
On a rebase conflict: keep both sides' intent, finish the rebase, run again. On a red test: find out whether it also fails on ${BASE} (use a separate worktree, never ${MAIN}). If this change broke it, fix it if that is small and certain, else merged=false with the exact problem. Never merge red because of this change. After the merge: ${S}/bin/item drop ${it.id}.`, { label: `merge:${it.id}`, phase: 'Merge', schema: M }))

async function one(it, l) {
  let r = it.known ? { reproduced: true, evidence: it.known, root_cause: 'see the item', failing_tests: [], defects: [], notes: 'Every defect, cause and test is in the findings page named above: read all of it. Its paths under /tmp/claude-0 belong to another machine and do not exist here. Where a defect has no test yet, write one first.' } : (await rep(it, l) || await rep(it, l))
  if (!r) return { id: it.id, state: 'failed', why: 'the reproducer died twice' }
  if (!r.reproduced) return { id: it.id, state: 'not reproduced', evidence: r.evidence, notes: r.notes }
  let f = it.fixed || await fix(it, l, r) || await fix(it, l, r)
  if (!f) return { id: it.id, state: 'failed', why: 'the fixer died twice', r }
  const found = [...f.new_defects_found]; let a = null, prev = null
  if (it.open) {
    prev = it.open
    const g = await fix(it, l, r, prev) || await fix(it, l, r, prev)
    if (!g) return { id: it.id, state: 'failed', why: 'the fixer died twice', open: prev }
    found.push(...g.new_defects_found); f = { ...g, tests: [...new Set([...f.tests, ...g.tests])] }
  }
  for (let k = 0; k < 4; k++) {
    a = await attack(it, l, f, prev)
    if (!a) a = await attack(it, l, f, prev)
    if (!a || !a.blockers.length) break
    log(`${it.id}: review ${k + 1} found ${a.blockers.length} blockers`)
    if (k === 3) break
    prev = a.blockers
    const g = await fix(it, l, r, a.blockers); if (g) { found.push(...g.new_defects_found); f = { ...g, tests: [...new Set([...f.tests, ...g.tests])] } }
  }
  if (!a) return { id: it.id, state: 'not reviewed', summary: f.summary, found }
  if (a.blockers.length) return { id: it.id, state: 'blocked', summary: f.summary, blockers: a.blockers, minor: a.minor, found }
  const m = await merge(it, l, f, a)
  log(`${it.id}: ${m && m.merged ? 'merged ' + m.commit : 'NOT merged'}`)
  return { id: it.id, state: m && m.merged ? 'merged' : 'not merged', commit: m && m.commit, problem: m && m.problem, summary: f.summary, tests: f.tests, left_open: f.left_open, requests: f.requests_to_other_owners, minor: a.minor, found }
}
return await one(args.item, { owner: args.item.owner })
