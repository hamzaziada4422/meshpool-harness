# Decisions

- 23 December, 21:00 UTC. The agents' worktrees are made by `tools/item`, on `design/<item>` branches, so `.claude/settings.local.json` is not changed. At most 8 agents at once (4 cores).
- No live key is set, so no paid call is made. Quality of real model writing is not measured; the report will say so.
- This session can publish artifacts, so the canvases are real Claude Design canvases. Only the lead publishes. They are private to the owner until the owner shares them.
- Artboards are kept in `docs/plan/look/boards/<canvas>/` as the source of what was published.
- The account has no design system yet, so the drawings use our own.
