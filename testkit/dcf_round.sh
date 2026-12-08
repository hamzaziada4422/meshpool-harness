#!/bin/bash
# One command for a DCF bench round on the Mac: fresh clone of the DCF branch, bench run (hard spend caps, DeepSeek from
# the app's saved settings), scrub personal paths, commit and push the results with [skip ci].
#   bash dcf_round.sh <round-name> <companies, e.g. adsk,orwe> <total-usd> <per-run-usd> [raw] [builder-model]
# Needs: the installed Meshpool app (its python and LibreOffice) and git push rights. Never commits app.log or .venv.
set -u
ROUND="${1:?round name}"; ONLY="${2:-adsk,orwe}"; TOTAL="${3:-4}"; PER="${4:-2}"; RAW="${5:-}"; MODEL="${6:-}"     # MODEL: the builder model for this run only, e.g. a strong one (the deck bench: Sonnet 7 vs flash 4)
BRANCH="claude/project-thread-emfadz"
APP="/Applications/Meshpool.app/Contents/Resources"
DIR="$HOME/harvey/dcf-bench-$ROUND-$(date +%Y%m%d-%H%M%S)"
git clone -q --branch "$BRANCH" https://github.com/hamzaziada4422/meshpool-harness "$DIR" || exit 1
cd "$DIR/app" || exit 1
OUT="$DIR/testkit/dcf_runs/$ROUND"; mkdir -p "$OUT"
PORT=8796; lsof -i :$PORT >/dev/null 2>&1 && PORT=8797
# Isolated data home: never the real app folder (its chats, office server and settings stay untouched). Only the
# settings file is copied in, read-only, so the run keeps the saved model key.
BENCH_HOME="$(mktemp -d "${TMPDIR:-/tmp}/meshpool-bench-XXXXXX")"
for REAL in "$HOME/Library/Application Support/meshpool" "$HOME/Library/Application Support/Meshpool"; do
  [ -f "$REAL/meshpool.config" ] && cp "$REAL/meshpool.config" "$BENCH_HOME/meshpool.config" && break
done
if [ -n "$MODEL" ]; then            # the builder model, in the isolated settings only; the real settings stay as they are
  touch "$BENCH_HOME/meshpool.config"
  grep -v '^MH_MODEL=' "$BENCH_HOME/meshpool.config" > "$BENCH_HOME/cfg.tmp"; echo "MH_MODEL=$MODEL" >> "$BENCH_HOME/cfg.tmp"
  mv "$BENCH_HOME/cfg.tmp" "$BENCH_HOME/meshpool.config"
fi
export MESHPOOL_HOME="$BENCH_HOME"
export MH_SLOTS_DIR="$BENCH_HOME/slots"; mkdir -p "$MH_SLOTS_DIR"   # its own slot locks: never Hamza's model slots
env -u MESHPOOL_API_KEY -u MESHPOOL_BASE_URL PYTHONPATH="$PWD" \
  MH_SOFFICE="$APP/app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice" \
  "$APP/python/bin/python3.12" ../testkit/dcf_md_bench.py --out "$OUT" --only "$ONLY" --budget "$TOTAL" \
  --per-run "$PER" --limit-min 40 --port $PORT ${RAW:+--raw} > "$OUT/bench.log" 2>&1
cd "$DIR" || exit 1
rm -f "$OUT/app.log"; find "$OUT" -name .venv -prune -exec rm -rf {} + 2>/dev/null
grep -rIl "/Users/" "$OUT" 2>/dev/null | xargs -r sed -i '' -E 's#/Users/[A-Za-z0-9._-]+#/Users/user#g'
git add testkit/dcf_runs && git commit -q -m "DCF bench $ROUND results [skip ci]" && \
  (git pull -q --no-rebase origin "$BRANCH"; git push -q origin "$BRANCH")
rm -rf "$BENCH_HOME"
echo "DONE $DIR"; tail -30 "$OUT/results.md" 2>/dev/null
