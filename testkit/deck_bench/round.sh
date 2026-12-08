#!/bin/bash
# One deck-bench round on the owner's Mac, as one script: fresh code (integration branch + the deck branch merged),
# a research diagnostic, five cold prompts through engines.forge.engine.solve, PDFs, results pushed to the deck branch.
#   bash testkit/deck_bench/round.sh ROUND_NAME            (e.g. 2026-12-07-r2)
# Uses the installed Meshpool app's Python, saved model settings and bundled LibreOffice. Never prints the key.
set -u
ROUND="${1:?round name}"
BASE="${BASE:-$HOME/mh-deckbench-round}"
REPO="https://github.com/hamzaziada4422/meshpool-harness.git"
INT="${INT:-claude/project-thread-o5iqjy}"
DECK="${DECK:-claude/project-thread-v0v8yd}"
BUDGET="${BUDGET:-3}"
unset MESHPOOL_API_KEY                       # the shell's copy is masked; the app's saved key is used instead
APP=/Applications/Meshpool.app
PY="${MH_BENCH_PY:-$(find "$APP" -type f -name 'python3*' -perm -u+x 2>/dev/null | grep -v -- '-config' | grep -vi libreoffice | head -1)}"
SOFFICE="$(find "$APP" -type f -name soffice -perm -u+x 2>/dev/null | head -1)"
[ -x "$PY" ] || { echo "no app python under $APP"; exit 2; }
mkdir -p "$BASE"; cd "$BASE" || exit 2
if [ ! -d code/.git ]; then git clone -q "$REPO" code || exit 2; fi
cd code && git fetch -q origin "$INT" "$DECK" && git checkout -q -B bench "origin/$INT" && \
  { git -c user.name=deckbench -c user.email=deckbench@localhost merge -q --no-edit "origin/$DECK" || \
    { echo "merge conflict: using the deck branch as it is (it carries the integration branch up to its last merge)"; \
      git merge --abort 2>/dev/null; git checkout -q -B bench "origin/$DECK"; }; } || { echo "checkout failed"; exit 3; }
HEAD_SHA=$(git rev-parse HEAD); INT_SHA=$(git rev-parse "origin/$INT"); DECK_SHA=$(git rev-parse "origin/$DECK")
cd "$BASE"
OUT="$BASE/out/$ROUND"; rm -rf "$OUT"; mkdir -p "$OUT"
export PYTHONPATH="$BASE/code/app"
# ISOLATED HOME: a bench run never touches the owner's real app data (his chat, usage ledger, kept office server). The
# model settings and key are copied once, read-only, from the real folder into a throwaway MESHPOOL_HOME; the run's stage
# lines, usage and office processes live and die there. (8 Dec 2026: a run on the real folder leaked into his own chat.)
REAL_HOME="${MESHPOOL_HOME:-$HOME/Library/Application Support/Meshpool}"
ISO_HOME="$(mktemp -d "${TMPDIR:-/tmp}/mh_bench_home.XXXXXX")"
for f in "$REAL_HOME"/*.config "$REAL_HOME"/settings* "$REAL_HOME"/config* "$REAL_HOME"/*.json; do
  [ -f "$f" ] && [ "$(wc -c < "$f")" -lt 200000 ] && cp "$f" "$ISO_HOME/" 2>/dev/null
done
export MESHPOOL_HOME="$ISO_HOME" MH_OFFICE_ISOLATED=1 MH_SLOTS_DIR="$ISO_HOME/slots"; mkdir -p "$MH_SLOTS_DIR"
trap 'rm -rf "$ISO_HOME"' EXIT
# the code runs from a checkout, not the app bundle: point it at the app's own LibreOffice, or the review panel
# cannot render the deck and no reviewer scores it (round 2: "the deck could not be rendered for review")
[ -n "$SOFFICE" ] && export MH_SOFFICE="$SOFFICE"
echo "{\"merged_head\": \"$HEAD_SHA\", \"o5iqjy\": \"$INT_SHA\", \"v0v8yd\": \"$DECK_SHA\", \"python\": \"$PY\"}" > "$OUT/code.json"
echo "== diagnostic"
"$PY" -P "$BASE/code/testkit/deck_bench/diag.py" "$OUT/diag.json" > "$OUT/diag.log" 2>&1; tail -c 1500 "$OUT/diag.log"; echo
# a round without research or without the review render measures the bench, not the app: stop before spending
"$PY" -c 'import json,sys; d=json.load(open(sys.argv[1])); ok=d["allowed"][0] and (d.get("soffice") or [None])[0]; print("preflight:", "ok" if ok else "FAILED", d["allowed"], d.get("soffice")); sys.exit(0 if ok else 1)' "$OUT/diag.json" || { echo "preflight failed; not running decks"; exit 6; }
for k in ${DECKS:-a b c d e}; do
  echo "== deck $k"
  mkdir -p "$OUT/$k"
  MH_LLM_TRACE="$OUT/$k/trace.jsonl" "$PY" -P "$BASE/code/testkit/deck_bench/run_deck.py" "$k" "$OUT/$k" "$BUDGET" > "$OUT/$k/stdout.log" 2> "$OUT/$k/stderr.log"
  tail -c 600 "$OUT/$k/stdout.log"; echo
  W="$OUT/$k/work"
  for f in qa.json review.json slides.json storyline.json synthesis.json frame.json; do
    g=$(find "$W" -name "$f" 2>/dev/null | head -1); [ -n "$g" ] && cp "$g" "$OUT/$k/$f"
  done
  d=$(ls -t $(find "$W" -name '*.pptx' 2>/dev/null) 2>/dev/null | head -1)
  if [ -n "$d" ]; then
    cp "$d" "$OUT/$k/deck.pptx"
    [ -n "$SOFFICE" ] && "$SOFFICE" -env:UserInstallation=file:///tmp/mh_bench_lo --headless --convert-to pdf \
      --outdir "$OUT/$k" "$OUT/$k/deck.pptx" >/dev/null 2>&1
  fi
done
# results onto the deck branch only (never the merged tree)
cd "$BASE"; rm -rf push; git clone -q --branch "$DECK" --single-branch "$REPO" push || exit 4
DEST="push/testkit/deck_runs/$ROUND"; mkdir -p "$DEST"
cp "$OUT/code.json" "$OUT/diag.json" "$DEST/" 2>/dev/null
for k in ${DECKS:-a b c d e}; do
  mkdir -p "$DEST/$k"
  for f in run.json qa.json review.json slides.json storyline.json synthesis.json frame.json dossier.json dossier.md \
           deck.pptx deck.pdf stdout.log stderr.log; do
    [ -f "$OUT/$k/$f" ] && [ "$(wc -c < "$OUT/$k/$f")" -lt 15000000 ] && cp "$OUT/$k/$f" "$DEST/$k/"
  done
done
# no personal paths in the repo (tests/test_fix_packaging_skills.py): the home folder becomes ~
grep -rIl -- "$HOME" "$DEST" 2>/dev/null | while read -r f; do H="$HOME" perl -pi -e 's#\Q$ENV{H}\E#~#g' "$f"; done
for k in ${DECKS:-a b c d e}; do                                # every prompt and reply of the run, compressed
  [ -f "$OUT/$k/trace.jsonl" ] && H="$HOME" perl -pe 's#\Q$ENV{H}\E#~#g' "$OUT/$k/trace.jsonl" | gzip -9 > "$DEST/$k/trace.jsonl.gz"
done
if grep -rIl -E "sk-[A-Za-z0-9]{16,}|Bearer [A-Za-z0-9._-]{20,}" "$DEST" >/dev/null 2>&1; then
  echo "a file looks like it holds a key; not pushing"; exit 5
fi
cd push && git add "testkit/deck_runs/$ROUND" && \
  git -c user.name=deckbench -c user.email=deckbench@localhost commit -q -m "deck bench $ROUND on $HEAD_SHA [skip ci]" && \
  for i in 1 2 3 4; do git push -q origin "$DECK" && break; sleep $((i * 4)); git pull -q --rebase origin "$DECK"; done
echo "pushed $(git rev-parse HEAD)"
