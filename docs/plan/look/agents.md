# For every agent of the look and quality team

The brief is `MESHPOOL_LOOK_AND_QUALITY.md` in this folder. Read sections 1, 2 and the part about your item first. Nobody is watching: never ask a question, take the safest sensible choice and put it in your result.

## Working on this machine

- 4 cores, shared by up to 8 agents. Anything heavy (more than one test file, a render, the app) goes through `testkit/heavy.sh`. Split a long run into parts. Give long commands a timeout.
- Code work: your own worktree, `/tmp/mp-swarm/wt/ID` on branch `design/ID` (`SWARM_BASE=design/integration /tmp/mp-swarm/bin/item new ID` makes it). First check: `git merge-base --is-ancestor 73fb768e HEAD`. Never edit or commit in `/home/user/meshpool-harness` itself, never touch another agent's worktree, never push.
- In every shell that runs Python or the app: `cd` to your worktree, then `. testkit/swarm_env.sh`. It blocks paid model calls. This machine adds real keys to outgoing calls by itself, so never unset it and never call a real model.
- Start the app with `testkit/dev_app.sh PORT HOME` on your own ports and stop it by process id. Never `pkill` by name or stop a process you found by matching its command line: only ids your own script saved (one agent stopped another's run that way).
- Never: `git reset --hard`, `git checkout -- .`, `git clean`, `git stash`, force push, a change to `main`. Never delete, skip or loosen a test to get green. A test of behaviour that was changed on purpose is rewritten, and the commit says why.
- Small commits, plain words, `[skip ci]` at the end of the subject, then the two trailer lines given in your prompt.
- Temporary files and pictures go to `/tmp/mp-look/tmp/ID`. In the repository only pictures the brief asks for, small (PNG under 300 KB or WebP).
- No new `MH_` setting. No second copy of a path: what you replace, you delete.
- Interface text through `T()` with keys in `ui/strings/en.json` and `ar.json`. "meshpool" in lower case, sentence case, short plain words, no em dashes, no all caps.
- Look at it: open every picture at full size with the Read tool, light and dark, before you call it done.

## The person in all pictures and artboards

Sara Haddad, engagement manager at Harlow & Reed, a consulting firm of 40 people in London with clients in the Gulf. Not a developer. Works on a laptop, 1440 wide, English and Arabic. Four projects:

| Project | What it is | Typical files |
|---|---|---|
| Najd Grocers growth plan | Riyadh supermarket chain, store openings 2027 to 2029 | Board paper on store openings.docx, Store economics model.xlsx, Growth plan for the board.pptx, ملخص خطة النمو.docx |
| Harbourline cost review | UK port operator, find 12m pounds of savings | Savings tracker.xlsx, Interview notes.docx, Cost review interim report.pdf, Supplier spend by category.csv |
| Office move | Harlow & Reed moves from Farringdon to Aldgate in March 2027 | Office move memo.docx, Move budget.xlsx, Floor plan options.pdf, Moving day checklist.docx |
| Proposals | Bids and credentials | Proposal for Westgate Hospitals.pptx, Fee estimate.xlsx, Team CVs.docx |

Connected apps: Outlook, Google Drive. Scheduled: "Monday client news" (Mondays 08:00) and "Weekly savings summary" (Fridays 16:00). One job running, one failed. Today is Wednesday 23 December 2026. All names and firms are invented. `testkit/look_profile.py` makes it all; the page pictures of the files are in `/tmp/mp-look/files/pages/`, listed in `/tmp/mp-look/files/index.json`.
