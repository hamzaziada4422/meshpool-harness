# Working in more than one cloud session

The first session leads. Its board is `../board.md`, its rules are section 2 of `../brief.md`. Other sessions take the work listed for them below and nothing else. The user's experience comes first, then edits, understanding what is meant whatever the model, and being correct.

## Who does what

| Session | Branch | Work, in this order |
|---|---|---|
| lead | `swarm/integration` | section 6 bugs, the 14 UX items in `../ux/`, INTENT, EDITS, REVIEWEDITS, CORRECT, the deck items of wave 1, all merges, the gate, the report |
| documents and decks | `swarm/cloud-docs` | EXCEL, WORD, STORY, LIBRARY, MASTERS, then O3 (data analysis and charts outside decks) and DK11 (icons, pictures, logos, maps) |
| features | `swarm/cloud-features` | G8, G11, G1, G2, G12, then G4, G3, G6 (sharing and export), F2 (bundles, "Download all", G7), G5 (artifacts: versions, compare, edit a part; start it after B5 is merged) |
| platform | `swarm/cloud-platform` | T2 second half (`agent_guards.py`, `check_guard.py`; not `core.py`), P1 (crashes, memory, long sessions), P2 (Windows and Mac differences), the bug hunt rounds of section 9 that need no change to the chat screens, then P3 (security review of what the swarm adds) |
| look and quality | `design/integration` | its own brief, `docs/plan/look/MESHPOOL_LOOK_AND_QUALITY.md` |

## What is there already

Branches `swarm/EXCEL WORD STORY LIBRARY MASTERS G8 G11 G1 G2 G12` hold work the first session began: failing tests, in most cases part of the fix, sometimes a last commit of unfinished work. The findings are in this folder (`repro-*.json`, `fix-*.json`). Go on from there; do not start again. G2 and G12 have failing tests and no findings page.

## Setup

1. `git fetch origin && git switch -c YOUR_BRANCH origin/swarm/integration`, then `git merge-base --is-ancestor 73fb768e HEAD`. Push it. Push only your own branch and the item branches named above.
2. Section 3 of the brief: the Python environment at `~/.mp-swarm`, and the file format schemas (`cd app && python -m engines.forge.ooxml_check --install-schemas`), both before you source anything. Then source `testkit/swarm_env.sh` in every shell. It blocks paid model calls: these machines add real keys to outgoing calls by themselves.
3. `mkdir -p /tmp/mp-swarm/bin /tmp/mp-swarm/wt /tmp/mp-swarm/tmp`, copy `../tools/*` to `/tmp/mp-swarm/bin`, `export SWARM_BASE=YOUR_BRANCH`.
4. `testkit/heavy.sh` has no order, and jobs starve. Run `bin/dispatch.py` in the background (it reads a file `prio` beside it: the item names that go first).
5. `tools/lanes.js` is the workflow: reproduce, fix, attack, merge. Copy it, run it with `args: {base: "YOUR_BRANCH", session: "your session's link", lanes: [{owner, items: [{id, n, task, deck, known}]}]}`. `known` skips the reproduce step. `n` gives the ports. Put branch and SWARM_BASE in the merge agents' shell.

## Lessons from the first three hours

- **At most 8 agents at once on 4 cores.** The first session ran 36. Everything waited, reviews took an hour, and nothing merged for three hours.
- `tools/item` and `tools/dispatch.py` changed on 23 December at 20:50: copy them again. Merges have their own test lane, the order in `prio` counts, a commit of notes alone no longer makes a merge test twice, and pushes work from a shell that blocks paid calls.
- Finish and merge items before starting new ones. Two or three lanes at the start is right.
- A worktree takes 0.6 GB. Drop it after the merge, clean your temporary folder, watch `df -h /`.
- If ecma-international.org refuses the connection, the same file format schemas are in `app/engines/office_kits/deck/third_party/pptx/scripts/office/schemas/ISO-IEC29500-4_2016`.
- `git push` fails in a shell that sourced `testkit/swarm_env.sh`. `tools/item merge` now handles that; a push by hand needs a clean shell.
- Background commands end after 30 minutes unless you give a longer timeout.

## Handing work back

After each merged item: merge `origin/swarm/integration` into your branch (at least every two hours too), run the item's tests, push, and send the lead one short message with `send_message`: the item, the commit, what a user notices, the tests to run, what is open. The lead merges your branch into `swarm/integration`. Send only finished, reviewed items. No pull request, nothing to `main`, no release. Do not edit `../board.md`, `../decisions.md` or `../report.md`; keep your notes in `../handover/YOUR-SESSION.md`. If the lead does not answer, go on. When your list is done, say so and stop.

## Sessions

- documents and decks: session_01Pf4xaPWKHkrJKRX7FEi2Mv
- features: session_01Pf4xaNpB3ikdhFzcFyeuVb
- platform: session_01Pf4xaPTk1nrUvwaZ3FVLYd
- look and quality: session_01Pf4xaLtZBPi2Sn4ibeimox
