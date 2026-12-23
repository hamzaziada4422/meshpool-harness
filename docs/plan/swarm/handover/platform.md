# Platform session: where it stands

Branch `swarm/cloud-platform`. Item branches `swarm/P-*` are pushed as a safe copy; none is merged before its review passed. Setup as in README.md; the rules given to agents are in `/tmp/mp-swarm/AGENT.md` (made from section 2 of the brief and `tools/lanes.js`). Each item gets a separate reviewer before the merge.

| Item | Branch | State |
|---|---|---|
| Models that misbehave (`testkit/bad_models.py`), section 1 of bar.md | P-bad | merged; a mistake in the script is fixed on P-outcome |
| The app says what was not done; hand edits stay | P-outcome | third review: merge. Waits for INTENT in swarm/integration (it contains INTENT), the lead knows |
| T2 second half: agent_guards.py, check_guard.py | P-T2B | merged. Normal calls refused: 47 of 53 (Work) and 23 of 53 (Code) before, 0 after |
| P1 crashes, memory, leftover processes | P-memory | merged (d11552bf0) |
| P1 long sessions | P-long | review found 6 blockers (reopened chats with pictures, Undo copies lost when the data folder moved), author fixing |
| P2 Windows (simulated only) | P-win | merged (7845546d7) after four reviews |
| P2 Mac and cloud folders (simulated only) | P-mac | third look: Undo still loses files that are only in the cloud in three cases; author replaces the special cases by one rule (moved files are found by identity), then merges the base in and a fourth look |
| Bug hunt round 1 | P-net (N1 to N7), P-files | P-files merged (e6f253b30): H1, H4, H9, H10, H12. P-net: three blockers from the review (it gave up on failures that used to recover), being fixed. Open: H2, H5, H7 after P-mac and P-long; H6 after EDITS; H8 and H11 belong to others |
| Bug hunt round 2 | P-hunt3 (upgrades, damaged Office files), P-hunt4 (hostile content, limits, ten chats) | finders running |
| After P-outcome is in | | small hook after every shell step (old encodings check from the features session), copies of files outside the folder that a command names |
| P3 security review of what the swarm adds | | last |

## Notes

- The first tables of bad_models.py (102 of 144, 28 and 29 of 69) counted some repairs as failures: a note of the app that quotes the request restarted the script. Corrected: 30 of 69 before, 32 with INTENT, EDITS and CORRECT.
- Agents are started one at a time, at most 8 at once.
- Merging is done with /tmp/mp-swarm/bin/itemm (merges the base into the item branch instead of rebasing: branches with a merge inside cannot be rebased). If the container is new: copy of tools/item with `rebase $BASE` replaced by `merge --no-edit $BASE`.
- tests/test_fix_tokens_agent.py::test_non_codex_lanes_prefix_does_not_grow fails on swarm/integration itself (8,321 of 8,000 tokens); reported to the lead.
