# Platform session: where it stands

Branch `swarm/cloud-platform`. Item branches `swarm/P-*`. Setup as in README.md; the rules given to agents are in `/tmp/mp-swarm/AGENT.md` (made from section 2 of the brief and `tools/lanes.js`). Agents are started one by one, at most 8 at a time; each item gets a separate reviewer before the merge.

| Item | Branch | State |
|---|---|---|
| T2 second half: refusal rules in agent_guards.py and check_guard.py | P-T2B | fixed, in review |
| P1 crashes, memory, leftover processes | P-memory | running |
| P1 long sessions | P-long | running |
| P2 Windows differences (simulated only) | P-win | running |
| P2 Mac and cloud folders (simulated only) | P-mac | running |
| Bug hunt, section 9, areas without chat screens | | next |
| P3 security review of what the swarm adds | | last |

## Notes

- T2: 47 of 53 everyday calls were refused in Work and 23 of 53 in Code before the change, none after.
