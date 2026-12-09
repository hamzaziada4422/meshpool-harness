#!/bin/bash
# One command for a DCF bench round on the Mac: fresh clone of the DCF branch, bench run (hard spend caps, DeepSeek from
# the app's saved settings), scrub personal paths, commit and push the results with [skip ci].
#   bash dcf_round.sh <round-name> <companies, e.g. adsk,orwe> <total-usd> <per-run-usd> [raw] [builder-model]
#   BENCH_ANTHROPIC=1 bash dcf_round.sh ...   builder on Anthropic with ANTHROPIC_API_KEY from ~/.meshpool-bench.env (default claude-sonnet-5-5)
# Needs: the installed Meshpool app (its python and LibreOffice) and git push rights. Never commits app.log or .venv.
set -u
bash "$(dirname "$0")/bench_cleanup.sh" --need-gb 5 2>/dev/null   # free space first when the disk is under 5 GB
source "$(dirname "$0")/research_lock.sh"; research_lock_take 12   # one run researches at a time (search engines rate-limit one IP)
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
if [ -n "${BENCH_ANTHROPIC:-}" ]; then   # builder on Anthropic directly: the key is read from the bench env file, written only to
  # this run's temp config (deleted at the end) and never printed
  KEYFILE="$HOME/.meshpool-bench.env"
  [ -f "$KEYFILE" ] || { echo "no $KEYFILE"; exit 1; }
  AKEY="$(grep -E '^(export )?ANTHROPIC_API_KEY=' "$KEYFILE" | head -1 | sed -E 's/^(export )?ANTHROPIC_API_KEY=//; s/^["'"'"']//; s/["'"'"']$//')"
  [ -n "$AKEY" ] || { echo "no ANTHROPIC_API_KEY in $KEYFILE"; exit 1; }
  touch "$BENCH_HOME/meshpool.config"
  grep -vE '^(MESHPOOL_API_KEY|MESHPOOL_BASE_URL|MH_API_KIND|MH_API_WIRE|MH_MODEL|MH_PROVIDER|MH_WIRE|MH_HARNESS_PROFILE|MH_API_VERSION|MH_AUTH_HEADER[A-Z_]*|MH_EXTRA_HEADER[A-Z_]*)=' "$BENCH_HOME/meshpool.config" > "$BENCH_HOME/cfg.tmp"
  { echo "MESHPOOL_BASE_URL=https://api.anthropic.com/v1"; echo "MESHPOOL_API_KEY=$AKEY"; echo "MH_API_KIND=anthropic"
    echo "MH_API_WIRE=anthropic"; echo "MH_MODEL=${MODEL:-claude-sonnet-5-5}"; } >> "$BENCH_HOME/cfg.tmp"
  mv "$BENCH_HOME/cfg.tmp" "$BENCH_HOME/meshpool.config"; chmod 600 "$BENCH_HOME/meshpool.config"; unset AKEY
fi
export MESHPOOL_HOME="$BENCH_HOME"
export MH_DEBUG_MAXTOK=1   # logs the output limit each request really sends
export MH_SLOTS_DIR="$BENCH_HOME/slots"; mkdir -p "$MH_SLOTS_DIR"   # its own slot locks: never Hamza's model slots
env -u MESHPOOL_API_KEY -u MESHPOOL_BASE_URL PYTHONPATH="$PWD" \
  MH_SOFFICE="$APP/app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice" \
  "$APP/python/bin/python3.12" ../testkit/dcf_md_bench.py --out "$OUT" --only "$ONLY" --budget "$TOTAL" \
  --per-run "$PER" --limit-min 40 --port $PORT ${RAW:+--raw} > "$OUT/bench.log" 2>&1
cd "$DIR" || exit 1
rm -f "$OUT/app.log"; find "$OUT" -name .venv -prune -exec rm -rf {} + 2>/dev/null
grep -rIl "/Users/" "$OUT" 2>/dev/null | xargs -r sed -i '' -E 's#/Users/[A-Za-z0-9._-]+#/Users/user#g'
grep -rIlE 'sk-[A-Za-z0-9_-]{20,}|ANTHROPIC_API_KEY=[^ ]+' "$OUT" 2>/dev/null | xargs -r sed -i '' -E 's#sk-[A-Za-z0-9_-]{20,}#sk-REDACTED#g; s#ANTHROPIC_API_KEY=[^ ]+#ANTHROPIC_API_KEY=REDACTED#g'   # never commit a key
git add testkit/dcf_runs && git commit -q -m "DCF bench $ROUND results [skip ci]" && \
  (git pull -q --no-rebase origin "$BRANCH"; git push -q origin "$BRANCH")
rm -rf "$BENCH_HOME"
echo "DONE $DIR"; tail -30 "$OUT/results.md" 2>/dev/null
# the run is pushed: its clone goes (the shared cleanup also sweeps any older bench folder after 30 minutes)
cd "$HOME" && rm -rf "$DIR"
