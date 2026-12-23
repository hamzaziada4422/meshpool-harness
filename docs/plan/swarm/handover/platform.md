# Platform session: where it stands

Branch `swarm/cloud-platform`. Item branches `swarm/P-*` are pushed as a safe copy; none is merged before its review passed. Setup as in README.md; the rules given to agents are in `/tmp/mp-swarm/AGENT.md` (made from section 2 of the brief and `tools/lanes.js`). Each item gets a separate reviewer before the merge.

| Item | Branch | State |
|---|---|---|
| Models that misbehave (`testkit/bad_models.py`), section 1 of bar.md | P-bad | merged; a mistake in the script is fixed on P-outcome |
| The app says what was not done; hand edits stay | P-outcome | rewritten after the first review (compares files before and after, never tells the model to undo): 0 wrong sentences on the reviewer's 117 right turns (23 before). Second review running. Merge only after INTENT is in integration, with the newest INTENT merged in first |
| T2 second half: agent_guards.py, check_guard.py | P-T2B | merged. Normal calls refused: 47 of 53 (Work) and 23 of 53 (Code) before, 0 after |
| P1 crashes, memory, leftover processes | P-memory | review found 6 blockers (clock change ends a live dev server, two apps on one data folder, waiting messages lost), author fixing |
| P1 long sessions | P-long | review found 6 blockers (reopened chats with pictures, Undo copies lost when the data folder moved), author fixing |
| P2 Windows (simulated only) | P-win | second review: 2 blockers (rm after pushd/popd not asked, a half-finished Undo), author fixing |
| P2 Mac and cloud folders (simulated only) | P-mac | four more blockers fixed in c5d09b9bd, third look running |
| Bug hunt round 1 | P-net (N1 to N7), P-files (H1, H4, H9, H10, H12) | all 19 findings checked by a second tester, see hunt.md. P-net done, in review; P-files being fixed. H2, H5, H7 after P-mac, P-win and P-long; H6 after EDITS |
| P3 security review of what the swarm adds | | last |

## Notes

- The first tables of bad_models.py (102 of 144, 28 and 29 of 69) counted some repairs as failures: a note of the app that quotes the request restarted the script. Corrected: 30 of 69 before, 32 with INTENT, EDITS and CORRECT.
- Agents are started one at a time, at most 8 at once.
