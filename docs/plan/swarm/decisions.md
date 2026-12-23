# Decisions

- 17:08 UTC. The run is in a cloud container with 4 cores and 15 GB, not on a Mac. `HEAVY_SLOTS` is 2. Workflows on this machine run at most 8 agents at once.
- 17:08. Based on `79e6d1de`, the newest commit of `claude/admiring-wozniak-qnod9a` (73fb768e plus later work). Another session is still pushing there, so it is merged in every two hours.
- 17:08. The container's proxy adds real keys to calls to `llm.meshpool.ai` and `api.deepseek.com`. `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are not set, so no live call is allowed. Every shell sources `testkit/swarm_env.sh`, which blocks them.
- 17:08. No Windows or Mac here. P2 can only check by reading and by faking the platform; the report says so.
- 18:27 merged the other branch into swarm/integration (4 commits, up to b74b7cbe).
- 18:45 the owner changed two things: the run goes on until everything in the brief is done (the 12 hour limit no longer holds), and other issues found on the way are fixed too. The user's experience is the most important thing: when two items compete, the one a user feels more goes first. The rules in section 2 of the brief still hold, and so does "do not merge to main, do not release".
