# Working in this repository

The app lives in `app/` (Python; tests in `app/tests`, run from `app/` with `python -m pytest tests/<file> -q`).
Packaging is in `packaging/`, the practical and grading kits in `testkit/`, design notes in `docs/dev/`.

## Ground rules

- Don't loosen any validator threshold or rule to make a test pass. If a fix changes a check result, explain in the
  commit why the old result was wrong.
- Output files and check results stay the same except where a bug fix changes them. Show the before and after for
  each change.
- Small commits, each with a test. Don't mark a phase or task done while its tests fail.
- Keep macOS, Windows and Linux working. Guard platform-specific code, and say what could not be checked on Linux.
- If LibreOffice isn't installed, keep today's behaviour: structure checks run, value checks are reported as not run,
  and the user is told how to install it.

## LibreOffice: one owner

`app/meshpool_harness/office_runtime/` is the only way into LibreOffice. Nothing else may start `soffice`,
`libreoffice` or a `--convert-to` command. `tests/test_office_single_owner.py` fails on any new place that does;
its `PENDING` list holds the places still being moved and must end up empty.

Use the API:

| Need | Call |
|---|---|
| Is there a LibreOffice? | `office_runtime.available()` / `find_soffice()` / `unavailable_reason()` |
| Any conversion | `office_runtime.convert(src, to, out_dir, timeout=, recalc=, infilter=)` → `Path` |
| PDF of a deck, document or workbook | `office_runtime.render_pdf(src, out_dir)` |
| Workbook with formulas recalculated | `office_runtime.recalc(xlsx, out_dir)` |
| Counters for a job (`MH_OFFICE_JOB`) | `office_runtime.job_stats()`, `office_runtime.write_qa(qa_json)` |
| Diagnostics | `office_runtime.status()`, `python -m meshpool_harness.office_runtime status` |

Errors: `office_runtime.Unavailable` (no LibreOffice: run structure checks only and say values were not checked)
and `office_runtime.ConvertFailed` (a `CalledProcessError`; `str()` is the plain reason). Never fall back to running
soffice yourself: the runtime has already restarted LibreOffice once and tried again.

How it works, so you don't rebuild it:

- **Which LibreOffice**: `MH_SOFFICE` (alias `SOFFICE`), then the bundled copy, then a system copy (PATH,
  `/Applications`, Program Files). The packaged app never uses a system copy.
- **One LibreOffice per app session**: a broker process (`python -m meshpool_harness.office_runtime serve`) is started
  detached by the first caller. It listens on 127.0.0.1, with the port and a token in `<home>/office/broker.json`
  (0600), and holds `broker.lock`. It exits after `MH_OFFICE_IDLE_S` idle (300 s), when every app process that used
  it has gone, and on SIGTERM/SIGINT/SIGHUP. Where it cannot be reached (a sandbox), the calling process runs the same
  engine itself. `MH_OFFICE_BROKER=0` forces that; the test suite sets it.
- **Drivers**: on Linux, one kept LibreOffice driven over UNO by `lo_worker.py`. On a Mac and on Windows, one-off
  conversions, one at a time, on a pre-started profile. LibreOffice's own Python is never started there, because it
  crashed and showed system crash windows. `MH_LO_RESIDENT=1/0` forces the UNO driver on or off.
- **Profile**: `<home>/office/profile-v<N>-<hash>`. It is built once and started once, so LibreOffice never restarts
  itself on first start. It has the bundled fonts, Segoe UI drawn as Selawik, recalculate-on-load for OOXML and ODF,
  and no recovery or autosave. Each runner works on a copy. Bump `profile.VERSION` when settings change.
- **Queue**: one queue, bounded (`MH_OFFICE_QUEUE`, 64). Time waiting is reported apart from time converting.
- **Cache**: keyed by the input's content SHA-256 (zip members without `docProps/core.xml`), the target, recalc and
  import filter, and the profile id. The file name does not count. Single flight; bounded by `MH_OFFICE_CACHE_MB`
  (256). `MH_CONVERT_CACHE=0` turns it off.
- **Health**: a hang or crash kills the whole process tree, restarts once and retries once. Two UNO failures in a row
  switch to the one-off driver for 10 minutes. A kept LibreOffice is replaced after `MH_OFFICE_RECYCLE_JOBS` (200)
  jobs or above `MH_OFFICE_RSS_MB` (1500 MB). The next broker kills LibreOffice processes left by a broker that was
  killed.

Agent-facing text (prompts, tool descriptions, docread messages) points agents to the `convert_document` tool, never
to running soffice in a shell.

## Commits and PRs

Commit messages end with the attribution lines the session gives. No model identifiers in commits, PRs or code.
