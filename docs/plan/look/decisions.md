# Decisions

- 23 December, 21:00 UTC. The agents' worktrees are made by `tools/item`, on `design/<item>` branches, so `.claude/settings.local.json` is not changed. At most 8 agents at once (4 cores).
- No live key is set, so no paid call is made. Quality of real model writing is not measured; the report will say so.
- This session can publish artifacts, so the canvases are real Claude Design canvases. Only the lead publishes. They are private to the owner until the owner shares them.
- Artboards are kept in `docs/plan/look/boards/<canvas>/` as the source of what was published.
- The account has no design system yet, so the drawings use our own.
- 23 December. The owner approved, in this session, live model calls through llm.meshpool.ai up to 10 USD in total for the whole run. Only `testkit/live_run.py` may make them, one at a time, and it stops at 9.50. Every other shell keeps `swarm_env.sh` (blocked). Ledger: `live_calls.jsonl`. The first use is the "before" side of a small paired set on the code as it was at the start, so that "after" can be compared with it.
- The panel picks the direction, by the brief's rules, without waiting for the owner; the reasons go on the canvas and the owner can overrule it. The live set includes one cheap, weak model and one strong one, inside the same 10 USD.
- The "before" side of the live runs stops at 4.00 USD (not 4.50), so that the "after" side is sure to fit.
- Building order: tokens, type, icons and Arabic first, as no UX item touches them. A screen is rebuilt after its UX item has merged into swarm/integration.
