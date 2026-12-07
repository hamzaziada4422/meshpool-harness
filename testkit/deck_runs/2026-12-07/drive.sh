#!/bin/bash
# drive.sh CODE_APP_DIR OUT_DIR KEY BUDGET -> one deck with the installed app's Python and saved model settings
set -u
CODE=$1; OUT=$2; KEY=$3; BUDGET=$4
TOOLS="$(cd "$(dirname "$0")" && pwd)"
RES=/Applications/Meshpool.app/Contents/Resources
export MESHPOOL_HOME="$HOME/Library/Application Support/Meshpool"
export PATH="$RES/python/bin:/opt/homebrew/bin:$PATH" PYTHONPATH="$CODE" PYTHONUTF8=1 PYTHONNOUSERSITE=1 PYTHONIOENCODING=utf-8
export PYTHONDONTWRITEBYTECODE=1 MESHPOOL_CLI="$RES/meshpool" MH_REVIEW=1
# Like the desktop app: no shell overrides (a masked MESHPOOL_API_KEY in the shell would win), only the saved settings.
for v in $(env | grep -o "^\(MESHPOOL\|MH\)_[A-Z_]*" | grep -v "^MESHPOOL_HOME$\|^MESHPOOL_CLI$\|^MH_REVIEW$"); do unset "$v"; done
mkdir -p "$OUT"
cd "$OUT" && "$RES/python/bin/python3" -P "$TOOLS/run_deck.py" "$KEY" "$OUT" "$BUDGET" > "$OUT/stdout.log" 2> "$OUT/stderr.log"
tail -1 "$OUT/stdout.log"
