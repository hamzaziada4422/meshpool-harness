# How an agent is the model

The whole app runs for real and you write what the model would write. Nothing is paid. It tests the app, never the
default model: every output says `"model": "agent"`, and nothing made this way is a live result.

1. `cd <your worktree> && . testkit/swarm_env.sh`
2. Start the case in the background. `DIR` must be new, the app takes the port and the model server the next one:
   `python testkit/finance_case.py testkit/finance_cases/bakery-line --port 20400 --out DIR > DIR.log 2>&1 &`
3. `python testkit/agent_model.py next DIR/model` prints the request that has waited longest: only what is new in it.
   It ends after 90 seconds if nothing came (`--wait N`). Exit 0: a request, 1: nothing yet, 3: the case is finished.
4. Answer it. The command then waits for the next request and prints it (`--quiet`: it doesn't).
   - words: `python testkit/agent_model.py answer DIR/model 12 --file reply.md`, or `--text "..."`
   - tools: `... answer DIR/model 12 --calls calls.json`, with one `{"name": "...", "arguments": {...}}` or a list.
     For a long value write it to a file and put `{"$file": "/path/script.py"}` in its place.
5. `python testkit/agent_model.py status DIR/model` says what waits and what the calls were for.
6. At the end open every picture in `DIR/pages`, then read `DIR/reply.md` (with what the app put under the reply) and
   `DIR/result.json`.

What to know:

- Read the system text and the list of tools once. The page gives their paths and says "seen before" or "as before" later.
- A page cuts long parts and names the file with the rest. Search that file, don't print it.
- A call with a wrong tool or field is refused before the app sees it. Fix it, or send it with `--as-is` to test the app.
- `chat` is the talk with the person. Everything else is a side call and has no tools: give the form its system text
  asks for, mostly JSON and nothing around it. A review gets your honest view of what it shows, not a pass.
- Several requests can wait at once. Answer reviews of slides first: three waits in the deck engine are fixed in its
  code (`engines/forge/review.py` 120 and 180 s, `critics.py` 300 s, `build.py` 240 s). All other limits are lifted
  by the runner. `status` shows a call as "the app gave up waiting" when you were too late.
- While a deck is built the chat asks for the job's state: answer it with `office_job_status`, then the side calls.
- Do the work as well as you can: a weak answer hides the faults of the app. When the app sends your answer back, check
  if it is right. If it is wrong, answer as before and write the fault down with the number of the request.
- Follow the app's refusals. A way around them tests nothing.
- Keep your scripts and answers outside the checkout, and invent every company.

A case is `case.json` and a folder `files/`; the head of `testkit/finance_case.py` has the format. `--model-url` runs the
same case against another model server. Write a request number beside each fault: `DIR/model/0012/request.json` is proof.
