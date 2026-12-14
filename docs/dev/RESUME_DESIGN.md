# 0.0.32: why engines stopped on their own, and resumable builds

Status: root cause found and reproduced; wrong-chat progress fixed; resume implemented on the branch for all four
engines (checkpoint.py journal, runner auto-resume up to 2 times, dead-server adopt and resume, agent-loop turn
checkpoints). Checked with unit tests and the chaos testkit (`resume`, `dead`) under a 2-CPU, 3 GB cgroup. Not yet
checked with real model calls on a weak laptop.

## Root cause of the engine stopping on its own (Dec 10, MacBook Air M4, app 0.0.30)

The app's MCP pool stopped the office server while its build was still running.

- The office server is one pooled process. Its idle reaper (agent/mcp.py `_reap_loop`) stops a pooled server that has
  had no call in flight for MH_MCP_IDLE_S (60 s), checking every 15 s.
- make_deck and make_workbook answer after about 30 s ("still building") and the build goes on in a thread of the
  server. From then on the server has no call in flight, so 60 to 75 s later the reaper stopped it. The server's exit
  killed its engine (`OJ.kill_jobs`). The build was lost, and the agent rebuilt from scratch.
- Mac logs for 13:55 to 16:12 local: 29 `server_exit` incidents ("the client closed the connection or the server
  stopped; jobs still building: <id>"), 31 `job_lost` and 7 `job_lost_restart`. About 33 jobs never delivered. Each exit
  came 1:35 to 1:40 after its job started (for example 11:55:20 → 11:58:02 and 12:10:39 → 12:12:18 UTC). That gap is
  30 s for the call, plus 60 s idle, plus up to 15 s for the next reaper check.
- Ruled out:
  - The app did not restart (crash.log shows one start, at 13:42).
  - The macOS log shows no jetsam or memory kill of Meshpool, Python or LibreOffice.
  - Engine timeouts do not match the timing.
- Reproduced in testkit/reaper_repro.py. It uses the app's own pool and its own office server, with a stand-in engine
  and no model. Under a 2-CPU, 3 GB cgroup, MH_MCP_IDLE_S=20, two runs each:
  - 0.0.30 (19be93e0): the server was stopped at 55 to 58 s, 25 s after the call answered. The deck was lost, with the
    same `server_exit` incident text as the Mac.
  - The current branch (0.0.31 code plus this branch): the server was kept until the deck was delivered, and the pool
    stopped it afterwards.
- Fixed in 0.0.31 (5e26ce57, agent/busy.py):
  - The server holds a marker file while a job runs, and the reaper and chat close skip a server that holds one.
  - Holds in the packaged Mac app: packaging/mac/meshpool `exec`s the bundled python3, so the pid the pool watches is
    the server's own.

Other crash sources in the same logs. None of them explains the lost builds:

- 11 crashes of the bundled LibreOffice: EXC_BAD_ACCESS in `ScInputHandler::DelayTimer` about 2 s after start,
  headless Calc. 0.0.31 retries a crashed or killed LibreOffice run and keeps the output when it was written. It also
  clears the dead run's `.~lock` file, which made the retry's save abort.
- 9 aborts of a system `/Applications/LibreOffice.app` launched by python3, in `Desktop::Init`. 0.0.31 never uses a
  system LibreOffice in the packaged app (office_runtime.py). An agent's own shell script can still call one; that is
  the agent's tool, not a build engine.
- 14 "agent stall shell" incidents: the agent waiting on its own shell commands, not an engine.

## Wrong-chat progress (Costco deck)

Fixed on this branch.

Every progress line and check of a build goes through `checks.record()`, which picks its run with `checks.current()`.
The office server, and the engine processes it starts, never begin a turn: the app does that, in its own process. So
`current()` always fell through to `<home>/checks/current.json`, a pointer that every chat's turn rewrites when it
begins. When the user moved to another chat, that chat began a turn and received the Costco deck's "Deck: still
building" lines, its engine stages and its check rows.

The fix: `checks.bind_chat(chat)`, and MH_CHECK_CHAT for engine processes. Bound work records into that chat's newest
turn, found on disk when the turn began in another process, or into nothing; never into another chat's turn. Where it
is bound:

- the office server's per-call wrapper;
- `office_jobs.run`;
- the adopt thread;
- `still_running`;
- the engine's environment.

An engine that runs while the user starts a new turn in the same chat follows it into that turn. The tests are in
tests/test_build_progress_chat.py.

## Engines in scope

| Engine | Where it runs | Lost on a server stop or crash before 0.0.31 | Resume needed |
|---|---|---|---|
| Slides (make_deck, add/revise_slides) | engine process, 3–25 min | yes | yes |
| Sheets (make_workbook, DCF/LBO/3-statement recipes, agent loop) | engine process, 3–30 min | yes | yes |
| Data (analyse_data) | engine process, 2–15 min | yes | yes |
| Documents (make_document), DCF from filings (dcf_from_scanned) | inside the office server, within the call, seconds to ~2 min | no: a call is in flight, so the reaper never stops it | light (below) |

## Resume design

### Common layer

Proposed new module: agent/checkpoint.py, plus changes in office_jobs.py.

1. **Journal.** Each job folder gets `.checkpoint/`:
   - `meta.json`: engine, a request and inputs fingerprint, the model, the date line and the deck profile. A resumed
     build uses the same choices; a fingerprint mismatch means a fresh build.
   - `steps.jsonl`: one line per completed step, `{step, ts, files, sha}`, appended and fsynced.
   - Payload files, each written to a temporary file and `os.replace`d into place.
   - A step counts only once its journal line is written, so a step killed halfway is redone and is never half-read.
2. **API for engines:**
   - `cp = Checkpoint(out)`
   - `cp.get(step)`: the payload, or None
   - `cp.put(step, payload, files=())`
   - `cp.step(step, fn)`: get or run, then put
   - Engines read checkpoints only when MH_RESUME=1, so a normal build is unchanged.
3. **Who resumes, and when:**
   - **Engine dies while the server lives.** Covers LibreOffice taking Python down, an out-of-memory kill and a crash.
     `OJ.run` sees a non-zero or signal exit that is not Stop and not the deadline. It restarts the same command in the
     same folder with MH_RESUME=1, at most twice, and the chat sees "Deck: the engine stopped; resuming from writing
     the slides (5 of 9 steps kept)".
   - **Server dies.** Covers the app quitting, the server crashing or the server being killed. `adopt_orphans` on the
     next server start already takes over live or finished engines. It will also restart a dead engine whose folder
     holds a journal and no result, with MH_RESUME=1.
   - **Agent asks again for a lost build.** `disk_job` already reports "lost" for the same chat, engine, request and
     inputs. `new_job` reuses the lost job's folder with MH_RESUME=1 instead of making a new one. The LOST_REBUILDS
     limit then counts resumes that died at the same step, not every loss.
   - Stop and the deadline never resume.
4. **Billing and honesty:**
   - Model calls are not repeated for kept steps.
   - The report says the build was resumed and from which step.
   - The usage task stays the job's own.

### Slides

The existing seam is `FORGE_START_FROM` (build.py:3037), which `revise_deck` uses today. It loads facts.json,
storyline.json and slides.json and skips research through content. Checkpoint steps, in order:

1. `research`: dossier.json, already on disk; the machine-wide search and page cache makes refetching cheap.
2. `facts`: the facts after peers, packfacts, workbook facts and sizing. Today these exist only in memory until the
   end; they will be written as facts.json at this step.
3. `synthesis`: synthesis.json, already written.
4. `frame`: frame.json, already written.
5. `storyline`: storyline.json, already written.
6. `slide:NN`: each slide's content saved as soon as its call returns. Content runs 6 calls at a time, so a kill
   mid-pool keeps the finished slides and redoes only the rest.
7. `drawn`: deck.pptx and slides.json after the first draw.
8. `repair:k` and `review:k`: the deck, slides.json and the round's findings after each repair or review round.
9. `final`: the post-steps (cover words, closing, gates, claims) are short and rerun.

Two fixes go with this:

- `FORGE_MODEL` is read at import time (build.py:33), before engine.py sets it. A resumed build must pin the model
  from meta.json.
- The 420 s budget restarts from the time already spent, stored in meta.json, so a resume does not get a second full
  budget of review rounds.

### Sheets

- **Recipe pipeline** (DCF, LBO, comps, three-statement). Checkpoints:
  - `dossier`;
  - `spec:k`: each `PL.build` JSON result;
  - `xlsx:k`: the workbook saved from it;
  - `review:k`: already in .run/review.json and .run/review/round{k}/.

  A resume restarts at round k+1 from the best copy so far, so a killed recalc or review round costs one round, not
  the whole build.
- **SEC fetch.** The three-statement path fetches companyfacts with no cache_dir (pipeline.py:170). The job folder
  becomes its cache, so a resume does not refetch.
- **Agent loop** (core/loop.py).
  - Today the transcript is written only in `finally`, so a kill loses it. It will be appended turn by turn, with
    compaction applied, and fsynced.
  - The files the model wrote are already in the job folder.
  - A resume reloads the message history and adds one note: the build was interrupted after turn N, here are the
    files so far, continue from there.
  - It starts with the turn count it had already used, so a resume never gets more turns than a single build.

### Data

The same incremental transcript and resume as the sheets agent loop.

- analysis.py, the charts and evidence.csv are already in the job folder.
- The quote sources loaded from the inputs are saved as a `sources` step and are not re-extracted.

### Documents and DCF from filings

These run inside the office server, within the call, so the idle reaper cannot stop them.

- If the server dies mid-call, the call fails and the agent calls again.
- The resume is that the costly parts are cached by a fingerprint of request and inputs in the chat's job area:
  - make_document's clarity call;
  - dcf_from_scanned's extracted statements.
- So a repeated call skips them.

## Stress test plan

All four engines, under the weak cgroup (2 CPU, 3 GB), with no GitHub CI.

- **Kills:**
  - the engine, at a random step;
  - the server, mid-build;
  - LibreOffice, every 1 to 3 s.
- Each engine runs 5 builds per scenario.
- **Pass:**
  - every build delivers;
  - a resumed build repeats no kept step: its journal and its model-call count are compared with an uninterrupted
    build;
  - nothing is left running;
  - no progress line lands in another chat.
- testkit/engine_chaos.py runs these. It gets a "resume" scenario and runs a real engine against the staging model.
  The current chaos jobs call no model.
