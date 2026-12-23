# Platform session: where it stands

Branch `swarm/cloud-platform`. Item branches `swarm/P-*` are pushed as a safe copy; none is merged before its review passed. Setup as in README.md; the rules given to agents are in `/tmp/mp-swarm/AGENT.md` (made from section 2 of the brief and `tools/lanes.js`). Each item gets a separate reviewer before the merge.

| Item | Branch | State |
|---|---|---|
| Models that misbehave (`testkit/bad_models.py`), section 1 of bar.md | P-bad | merged; a mistake in the script is fixed on P-outcome |
| The app says what was not done; hand edits stay | P-outcome | built on INTENT, 65 of 69 hard cases end right or honest (30 before), in review. Order agreed with the lead: INTENT first, then this |
| T2 second half: agent_guards.py, check_guard.py | P-T2B | first review found 5 blockers, fixed, second review running |
| P1 crashes, memory, leftover processes | P-memory | done, in review |
| P1 long sessions | P-long | done, in review |
| P2 Windows (simulated only) | P-win | review found blockers, being fixed |
| P2 Mac and cloud folders (simulated only) | P-mac | review found 8 blockers, being fixed |
| Bug hunt round 1 | P-hunt1, P-hunt2 | 19 findings in hunt.md, being checked |
| P3 security review of what the swarm adds | | last |

## Notes

- The first tables of bad_models.py (102 of 144, 28 and 29 of 69) counted some repairs as failures: a note of the app that quotes the request restarted the script. Corrected: 30 of 69 before, 32 with INTENT, EDITS and CORRECT.
- Agents are started one at a time, at most 8 at once.
