# Golden flows

About 10,000 unit tests passed while a person's DCF never got written. Unit tests judge a function; a person judges the
file. The golden flows judge the file: the app's real chat loop, its real transport and its real tools run against a
replay model that misbehaves the way real models do, and every flow must end with a workbook, deck or memo that opens,
recalculates with no errors and passes the sourcing checks.

Run them: `cd app && MH_ALLOW_SYSTEM_SOFFICE=1 python3 -m pytest -q -p no:cacheprovider -m golden tests` (about 2 minutes,
needs LibreOffice). They are also part of the full suite, and a named step of `testkit/preflight.sh` (`golden-flows`) and
of the CI mirror (`testkit/mirror_tests_yml.sh`, step `golden`). **A release is not cut while this step is red.**

## What runs

- `tests/golden/replay.py`: a real HTTP endpoint speaking OpenAI chat completions (streaming). A script of steps, in
  order: `Say`, `Call` (a tool call), `Truncated` (a call cut at the output limit, `finish_reason: length`), `Stall`
  (promises work, calls nothing), `HttpError` (429, 500, 502...), `Drop` (the connection dies mid-reply), `Hang`, and
  `outage=N` (the first N requests, health checks included, get 503). `Do(fn)` picks the tool names the chat offers.
  `write_file`, `run` and `office` build the usual steps. The app health check (one-token request) is answered, not
  counted as a turn.
- `tests/golden/harness.py`: `run_flow` starts a real chat in a temp folder (full access, the real office MCP server), sends
  the ask and waits for it to finish; the outcome has the final state, every request the model was sent, the files and the
  error events. `send_again` is the user's next message.
- `tests/golden/verify.py`: what a real file means. xlsx: opens, recalculates in LibreOffice with no error value, live
  formulas, every typed-in number on an inputs sheet has a real source (not "user provided"). pptx: opens, every title is a
  sentence, no placeholder. docx: opens, headings, body, no placeholder.
- Flows: `test_golden_excel.py` (model builds a workbook by script; cut-off write, promise with no call, 429, 500, dropped
  reply, outage), `test_golden_dcf.py` (dcf_from_scanned: sent back for a revenue build, MD rubric and finish gate, a crash
  that names its place), `test_golden_documents.py` (deck, Word memo, research that ends in a cited memo).
- The endpoint is given a remote-looking name (`api.golden-replay.test`, resolved to this machine): the app treats a
  loopback endpoint as a local model server and skips outage handling. `tests/conftest.py` stubs the health check and sets
  `MH_RECOVER_MIN=0`; the golden conftest restores the real probe and a short recovery wait and backoff.

## Tool boundaries

Every place a tool turns an exception into text goes through `core/toolerr.describe`: the model gets the type, the message
and, for an unexpected type, the innermost meshpool line (`engines/sheets/scanned.py:120 in build_dcf`); the incident log
(`runs/logs/incidents.jsonl`, component `tool`, code `error`) gets the whole path as `trace`. `mcp_stdio.serve` logs the
exception behind any `raise ToolFailed(...)` made inside an `except`. A `TypeError` raised inside a tool is no longer called
"Bad arguments" unless the call really did not fit the tool. `tests/test_tool_boundaries_keep_tracebacks.py` fails when a
handler in a tool module (`*_mcp_server.py`, `mcp_stdio.py`, `mcp.py`, `core/tools.py`) catches an unexpected exception and
returns or raises text built from it without `describe`, `_err`, `incidents.record` or `swallowed`.

## Adding a flow

1. Write the model's turns as steps. Take a real chat when you have one: `python3 testkit/golden_capture.py "<chat folder>"`
   on the computer it ran on writes the model's turns as JSON (long text becomes filler of the same length unless you pass
   `--keep-content`); `replay.from_captured(path)` plays it.
2. `out = run_flow(proj, model(*steps), ask)`, then check the file with `verify` and assert what the model was told
   (`out.sent_to_model()`).
3. A bug found in use gets a flow that reproduces it before it gets a fix.

## Known limits

The engines that call a model themselves (`make_deck`, `make_spreadsheet`, the DCF reviewers) are not driven here: the
replay cannot answer a forge engine, and a paid run is not a test. Their tools run through the model-built path
(script, `check_deck`, `make_document`) and the DCF engine runs with its live research and review off. A DCF built by a
model's own script is refused by the DCF guard (`a DCF is built by dcf_from_scanned`); when the DCF redesign (free build,
checks review and send back) lands, add the free-build flow next to `test_golden_dcf.py`.
