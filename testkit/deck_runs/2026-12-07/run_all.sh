#!/bin/bash
# Deck benchmark on the 0.0.29 integration code: fresh clone, o5iqjy + merge of v0v8yd (icons), 5 cold prompts,
# PDFs, icon counts, summary; outputs committed [skip ci] on top of origin/claude/project-thread-v0v8yd only.
set -u
TOOLS="$(cd "$(dirname "$0")" && pwd)"
LOG="$TOOLS/run_all.log"
exec >>"$LOG" 2>&1
echo "=== run_all start $(date)"
CAP=15
CLONE=~/mh-deckbench
PUSHWT=~/mh-deckbench-push
PY=/Applications/Meshpool.app/Contents/Resources/python/bin/python3
URL=https://github.com/hamzaziada4422/meshpool-harness.git

# 1-3. fresh clone, integration branch, merge icon work
rm -rf "$CLONE" "$PUSHWT"
git clone -q "$URL" "$CLONE" || { echo "FAIL clone"; exit 1; }
cd "$CLONE"
git fetch -q origin claude/project-thread-o5iqjy claude/project-thread-v0v8yd || { echo "FAIL fetch"; exit 1; }
INT=$(git rev-parse origin/claude/project-thread-o5iqjy); ICON=$(git rev-parse origin/claude/project-thread-v0v8yd)
git checkout -q -b bench-0029 "$INT"
git -c user.name="Hamza Ziada" merge --no-edit -q origin/claude/project-thread-v0v8yd || { echo "FAIL merge"; git status --short | head; exit 1; }
HEAD_SHA=$(git rev-parse HEAD)
VER=$(grep -o '"[0-9.]*"' app/meshpool_harness/__init__.py | head -1)
echo "o5iqjy=$INT v0v8yd=$ICON merged HEAD=$HEAD_SHA version=$VER"
ln -s /Applications/Meshpool.app/Contents/Resources/app/vendor app/vendor
RUNS="$TOOLS/runs"; rm -rf "$RUNS"; mkdir -p "$RUNS"
printf '{"o5iqjy": "%s", "v0v8yd": "%s", "merged_head": "%s", "harness_version": %s}\n' "$INT" "$ICON" "$HEAD_SHA" "$VER" > "$RUNS/code.json"

total() { "$PY" - "$RUNS" <<'EOF'
import json,sys,pathlib
t=0.0
for p in pathlib.Path(sys.argv[1]).glob("*/run.json"):
    try: t+=float(json.loads(p.read_text()).get("spend_usd") or 0)
    except Exception: pass
print(f"{t:.4f}")
EOF
}

# 4. the five prompts
for k in a b c d e; do
  T=$(total); LEFT=$(echo "$CAP - $T" | bc -l)
  if [ "$(echo "$LEFT <= 0.05" | bc -l)" = 1 ]; then echo "STOP: spend \$$T reached cap \$$CAP before $k"; break; fi
  B=$(echo "if ($LEFT < 2.5) $LEFT else 2.5" | bc -l)
  echo "deck $k budget \$$B (spent \$$T) $(date +%T)"
  "$TOOLS/drive.sh" "$CLONE/app" "$RUNS/$k" "$k" "$B"
done

# 5. collect outputs, PDFs, summary
"$PY" - "$RUNS" "$HEAD_SHA" <<'EOF'
import json,sys,pathlib,shutil,subprocess
H=pathlib.Path(sys.argv[1]); sha=sys.argv[2]
rows=[]; total=0.0
for d in sorted(H.glob("?")):
    rj=d/"run.json"
    if not rj.exists(): continue
    r=json.loads(rj.read_text()); w=d/"work"
    if r.get("deck_path") and pathlib.Path(r["deck_path"]).exists():
        shutil.copy(r["deck_path"], d/"deck.pptx")
        subprocess.run(["/opt/homebrew/bin/soffice","--headless","--convert-to","pdf","--outdir",str(d),str(d/"deck.pptx")],
                       capture_output=True, timeout=600)
    if w.exists():
        for name in ("synthesis.json","qa.json","review.json","slides.json","frame.json","dossier.md"):
            f=next(w.rglob(name), None)
            if f: shutil.copy(f, d/name)
        for f in list(w.rglob("*storyline*.json"))+list(w.rglob("*review*.log")):
            shutil.copy(f, d/f.name)
    total+=float(r.get("spend_usd") or 0)
    ips=r.get("icons_per_slide")
    models=", ".join("%s (%s)" % (m, v.get("calls")) for m,v in (r.get("by_model") or {}).items()) or "-"
    rows.append(f"| {d.name} | {r.get('seconds')}s | {models} | {r.get('calls')} | ${r.get('spend_usd')} "
                f"| {r.get('review_rounds','-')} | {(r.get('verdict') or r.get('status') or '-')[:140]} "
                f"| {ips if ips is not None else '-'} ({sum(ips) if ips else 0} total) | {(r.get('error') or '')[:160]} |")
md=[f"Code: merged HEAD {sha} (o5iqjy + v0v8yd), run through the installed app's Python and saved model settings.", "",
    "| Deck | Time | Models (calls) | Calls | Spend | Review rounds | Final verdict | Icons per slide | Errors |",
    "|---|---|---|---|---|---|---|---|---|", *rows, "", f"Total spend: ${total:.2f}"]
(H/"summary.md").write_text("\n".join(md)+"\n")
print("\n".join(md))
EOF

# 6. commit outputs only, on top of origin/claude/project-thread-v0v8yd
cd "$CLONE"
git worktree add -q -b push-v0v8yd "$PUSHWT" origin/claude/project-thread-v0v8yd || { echo "FAIL worktree"; exit 1; }
DEST="$PUSHWT/testkit/deck_runs/2026-12-07"; mkdir -p "$DEST"
cp "$TOOLS/run_deck.py" "$TOOLS/drive.sh" "$TOOLS/run_all.sh" "$RUNS/summary.md" "$RUNS/code.json" "$DEST/"
for d in "$RUNS"/?; do
  k=$(basename "$d"); mkdir -p "$DEST/$k"
  for f in run.json stdout.log stderr.log deck.pptx deck.pdf synthesis.json qa.json review.json slides.json frame.json dossier.md; do
    [ -f "$d/$f" ] && cp "$d/$f" "$DEST/$k/"
  done
  for f in "$d"/*storyline*.json "$d"/*review*.log; do [ -f "$f" ] && cp "$f" "$DEST/$k/"; done
done
cp "$LOG" "$DEST/run_all.log"
cd "$PUSHWT"
git add -f testkit/deck_runs/2026-12-07
git -c user.name="Hamza Ziada" commit -q -m "deck bench 2026-12-07: 5 cold prompts on 0.0.29 code (${HEAD_SHA:0:8}) [skip ci]

Code under test: claude/project-thread-o5iqjy ${INT:0:8} merged with claude/project-thread-v0v8yd ${ICON:0:8}.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && echo "committed $(git rev-parse HEAD)"
for i in 1 2 3 4; do
  if git push origin HEAD:claude/project-thread-v0v8yd; then echo "PUSHED $(git rev-parse HEAD)"; break; fi
  git fetch -q origin claude/project-thread-v0v8yd && git -c user.name="Hamza Ziada" merge --no-edit -q FETCH_HEAD -m "merge origin [skip ci]"
  sleep $((i*5))
done
echo "=== run_all end $(date)"
