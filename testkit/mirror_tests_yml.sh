#!/usr/bin/env bash
unset PYTHONUNBUFFERED   # CI does not set it; with it set, a print before os._exit still reaches the pipe
# Mirror of .github/workflows/tests.yml on one Linux machine, for the single-CI-run plan (0.0.29 integration thread).
# Usage: mirror_tests_yml.sh REPO PYTHON [extra pytest args]   e.g. mirror_tests_yml.sh ~/repo ~/venv3.10/bin/python -p randomly
# Runs the pr-fast steps, the golden flows (a named gate), then the pytest job's steps (wheel floor check, full suite with -rs -n auto and the junit
# report, ci_skips.py). Needs: bubblewrap, LibreOffice + python3-uno, poppler-utils, zsh, Selawik as "Segoe UI",
# and the job's packages installed into PYTHON (requirements-cli.txt playwright pytest pytest-xdist jsonschema pymupdf).
set -uo pipefail
REPO=${1:?repo}; PY=${2:?python}; shift 2
# Run under the environment a GitHub ubuntu runner gives the pytest job, not this container's: no PYTHONUNBUFFERED,
# no proxy or token variables, no ~/.gitconfig, CI=true, the Selawik font alias in a fresh HOME.
if [ -z "${MIRROR_CLEAN:-}" ]; then
  exec env -i MIRROR_CLEAN=1 OUT="${OUT:-}" PATH="$(dirname "$PY"):/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    HOME="${CI_HOME:-/home/claude/cihome}" USER=runner LANG=C.UTF-8 CI=true GITHUB_ACTIONS=true RUNNER_OS=Linux SHELL=/bin/bash \
    PLAYWRIGHT_BROWSERS_PATH="${MIRROR_PW:-/home/claude/pw}" MH_ALLOW_SYSTEM_SOFFICE=1 MH_PY310="${MH_PY310:-/home/claude/venv3.10/bin/python}" \
    HTTPS_PROXY="${HTTPS_PROXY:-}" https_proxy="${https_proxy:-}" NO_PROXY="${NO_PROXY:-}" no_proxy="${no_proxy:-}" SSL_CERT_FILE="${SSL_CERT_FILE:-}" REQUESTS_CA_BUNDLE="${REQUESTS_CA_BUNDLE:-}" \
    bash "$0" "$REPO" "$PY" "$@"
fi
export MH_ALLOW_SYSTEM_SOFFICE=1
export PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-/opt/pw-browsers}   # a venv's pip playwright may want another revision: point this at a folder of links
OUT=${OUT:-/tmp/mirror-$($PY -c 'import sys;print("%d.%d"%sys.version_info[:2])')-$(date +%H%M%S)}
mkdir -p "$OUT"; fail=0
step() { local name=$1; shift; echo "== $name"; if (cd "$REPO" && "$@") >"$OUT/$name.log" 2>&1; then echo "   ok"; else echo "   FAIL ($OUT/$name.log)"; tail -n 15 "$OUT/$name.log"; fail=1; fi; }
step lint        bash -c 'cd app && ruff check --isolated --select F821,F811,F841,F401,E722 meshpool_harness engines'
step s110        bash -c 'cd app && ruff check'
step ui_lint     "$PY" testkit/ui_lint.py
step flags_doc   "$PY" testkit/flags_doc.py --check
step imports     bash -c "cd app && '$PY' -c 'import meshpool_harness, meshpool_harness.ui.server, meshpool_harness.agent.core'"
step compile     "$PY" -m compileall -q app/meshpool_harness app/engines
step js_syntax   bash -c 'for f in app/meshpool_harness/ui/*.js; do node --check "$f" || exit 1; done'
step wheel_minos bash -c "'$PY' packaging/mac/wheel_minos.py closure -r packaging/requirements-cli.txt -c packaging/mac/constraints.txt && '$PY' packaging/mac/wheel_minos.py programs"
step fast        bash -c "cd app && '$PY' -m pytest -q -p no:cacheprovider -m fast -n auto tests"
step golden      bash -c "cd app && '$PY' -m pytest -q -p no:cacheprovider -m golden tests"      # the release gate: real flows end in real files (docs/dev/GOLDEN_FLOWS.md)
step full        bash -c "cd app && '$PY' -m pytest -q -p no:cacheprovider -rs -n auto --junitxml='$OUT/report.xml' $* tests"
step ci_skips    "$PY" packaging/ci_skips.py "$OUT/report.xml"
grep -E "^(FAILED|ERROR)|passed|failed" "$OUT/full.log" | tail -n 30
echo "logs: $OUT"; exit $fail
