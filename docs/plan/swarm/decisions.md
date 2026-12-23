# Decisions

- 17:08 UTC. The run is in a cloud container with 4 cores and 15 GB, not on a Mac. `HEAVY_SLOTS` is 2. Workflows on this machine run at most 8 agents at once.
- 17:08. Based on `79e6d1de`, the newest commit of `claude/admiring-wozniak-qnod9a` (73fb768e plus later work). Another session is still pushing there, so it is merged in every two hours.
- 17:08. The container's proxy adds real keys to calls to `llm.meshpool.ai` and `api.deepseek.com`. `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are not set, so no live call is allowed. Every shell sources `testkit/swarm_env.sh`, which blocks them.
- 17:08. No Windows or Mac here. P2 can only check by reading and by faking the platform; the report says so.
- 18:27 merged the other branch into swarm/integration (4 commits, up to b74b7cbe).
- 18:45 the owner changed two things: the run goes on until everything in the brief is done (the 12 hour limit no longer holds), and other issues found on the way are fixed too. The user's experience is the most important thing: when two items compete, the one a user feels more goes first. The rules in section 2 of the brief still hold, and so does "do not merge to main, do not release".
- 18:46 the owner added: accepting edits, understanding the intent whatever the model, and being correct. New items INTENT (with G9), EDITS, REVIEWEDITS and CORRECT. "Accept edits" can mean carrying out a change that is asked for or approving a change that was made; both are covered. Tested with deliberately weak scripted models, as live models are off.
- 19:46 heavy.sh has no order, and jobs waited an hour while newer ones got in. A dispatcher outside the repository now lets waiting jobs in by priority (items near merging first), then by age. The processor is at 97%, so there are still 2 slots.
- 19:59 UX study done; its 14 items go before the new features in the queue. UXALLOW first: rule_for() saves the bare tool exec_command for 'Always allow in this folder', so later commands run without a question. The same code is in the released 0.0.51.
- 20:22 the owner approved extra cloud sessions. Three share the swarm's work (documents, features, platform) and one runs the owner's second brief (look and quality). The split is in handover/README.md. The early wave 2 workflow here was stopped and its branches pushed, because this machine was far too full (load 32 on 4 cores).
- 20:28 the owner set a limit of 10 USD in total for live model calls, for the look and quality session only. Every other session stays at zero. Each call is logged in docs/plan/look/live_calls.jsonl on design/integration, and its runner stops at 9.50.
- 20:28 Claude Design canvases can be created from the cloud sessions (tested). The look session was given an empty one for its three directions.
