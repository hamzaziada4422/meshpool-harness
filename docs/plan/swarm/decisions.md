# Decisions

- 17:08 UTC. The run is in a cloud container with 4 cores and 15 GB, not on a Mac. `HEAVY_SLOTS` is 2. Workflows on this machine run at most 8 agents at once.
- 17:08. Based on `79e6d1de`, the newest commit of `claude/admiring-wozniak-qnod9a` (73fb768e plus later work). Another session is still pushing there, so it is merged in every two hours.
- 17:08. The container's proxy adds real keys to calls to `llm.meshpool.ai` and `api.deepseek.com`. `MESHPOOL_API_KEY` and `MESHPOOL_LIVE_BUDGET_USD` are not set, so no live call is allowed. Every shell sources `testkit/swarm_env.sh`, which blocks them.
- 17:08. No Windows or Mac here. P2 can only check by reading and by faking the platform; the report says so.
- 18:27 merged the other branch into swarm/integration (4 commits, up to b74b7cbe).
- G8, files the app could not read. Pages, Keynote and Numbers are read by our own small reader, from the app's own Python and lxml: nothing new is bundled. Tables saved by versions from before 2017 give their words only, with a line that says to export the file for the numbers.
- G8. .rar, .7z and .dwg get one sentence with what to save the file as. No licensed reader for them is bundled, so their contents are not listed either. An archive is listed, never unpacked. A .psd goes the way of a picture.
- G8. A text file in another encoding (UTF-16, Windows-1256, Windows-1252) keeps it when it is edited. When a new letter does not fit, XML and HTML get a numeric reference, any other file is saved as UTF-8. In the app's own editor such a file stays read only.
