<img src="app/meshpool_harness/ui/brand/mark.png" alt="meshpool" width="44">

# Contributing

## Quick start

You need Python 3.10 or newer. Node, LibreOffice and Chromium are optional: the checks and tests that need them
skip when they are missing.

```bash
git clone https://github.com/hamzaziada4422/meshpool-harness.git
cd meshpool-harness/app
pip install -r ../packaging/requirements-cli.txt -r ../packaging/requirements-tests.txt
python -m meshpool_harness ui
```

The app opens in your browser. To try it without a key, start the mock model and a throwaway app instead:
`bash testkit/dev_app.sh 8790 /tmp/mp-dev` from the repository root, then open http://127.0.0.1:8790.

Before you open a pull request, run what the pull request checks run (about 10 minutes in CI):

```bash
ruff check
python ../testkit/ui_lint.py
python ../testkit/flags_doc.py --check
python -m pytest -q -n auto tests
```

The interface is plain scripts in `app/meshpool_harness/ui` with no build step: edit and reload. `ui_lint.py` checks
that every script parses, that no two scripts define the same global, and that files stay within
`testkit/ui_budget.json`. If a file grows on purpose, run `python ../testkit/ui_lint.py --update` and commit the
budget with the change. An error that is caught and ignored on purpose calls `swallowed(exc, "where")` so it shows
in the log with `MH_DEBUG=1`; ruff fails on a bare `except: pass`.

## Rules

Plain rules, learned from building this harness:

1. **One change per pull request**, with a unit test, and all tests passing (`pytest -q tests`).
2. **Point to a failure.** Every change should name the failure it fixes (a task id, a transcript line, a count).
3. **Never tune on the test split.** Use the dev split; test tasks are for final measurement only.
4. **Measure cost, not just solves.** Report tokens or dollars per task when behaviour changes.
5. **Never commit keys.** Use `.env` (gitignored) or CI secrets.
6. **Write plainly.** Short sentences, no jargon.

See `docs/dev/PLUGINS.md` for the extension points (skills, model profiles, engines).
