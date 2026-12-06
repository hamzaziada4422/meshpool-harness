#!/usr/bin/env bash
# Finished-product plan P2: re-measure office and coding on the current tree, with repeats, and print the tables
# with 95% intervals. Same kits, tasks, graders and model pin as the published rounds (release016, release018); no
# new suite, no grader change, nothing tuned on the eval split (this only measures it).
#
#   testkit/remeasure_p2.sh [OUT_DIR] [--dry-run]
#
# Needs ~/.meshpool-bench.env (MESHPOOL_API_KEY, MESHPOOL_BASE_URL; never printed), Codex CLI 0.171 on PATH, Pi and
# Hermes for the coding arms, LibreOffice (MH_ALLOW_SYSTEM_SOFFICE=1). Each step has its own spend cap; the caps add up
# to US$14, the expected spend is US$5 to US$10 (see OWNER_ACTIONS.md for the estimate). Re-running resumes: finished
# runs are skipped.
#
# After it finishes: add the new results.jsonl files to testkit/routing_evidence.json, run
# `python testkit/routing_evidence.py --write`, review the diff of app/defaults/routing.json, and refresh the README
# and docs/BENCHMARKS.md tables from REPORT.md (losses included).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-docs/results/$(date +%Y-%m-%d)-remeasure}"
DRY=0; [[ "${2:-}" == "--dry-run" || "${1:-}" == "--dry-run" ]] && DRY=1
[[ "$OUT" == "--dry-run" ]] && OUT="docs/results/$(date +%Y-%m-%d)-remeasure"
export MH_MODEL="${MH_MODEL:-deepseek-v4.1-flash}" MH_ALLOW_SYSTEM_SOFFICE=1
export MH_CAPS='{"cache_hints": true, "cache": "auto"}'

if [[ $DRY == 0 ]]; then
  [[ -f ~/.meshpool-bench.env ]] || { echo "no ~/.meshpool-bench.env: see OWNER_ACTIONS.md" >&2; exit 2; }
  set -a; . ~/.meshpool-bench.env; set +a
  [[ -n "${MESHPOOL_API_KEY:-}" ]] || { echo "MESHPOOL_API_KEY is empty" >&2; exit 2; }
  command -v codex >/dev/null || { echo "codex CLI not on PATH (npm i -g @openai/codex@0.171.0)" >&2; exit 2; }
fi
run() { echo "+ $*"; [[ $DRY == 1 ]] || "$@"; }
B3="python3 testkit/bench3/run.py --model $MH_MODEL --parallel 2 --mp-src app --arms codex,mp-work"

# Office (documents): the README's four suites, both arms in the same hour, 3 runs per task (Office-7 had 6 runs in
# 0.0.16 and 3 in 0.0.18; 3 keeps the spend small while giving an interval).
run $B3 --out "$OUT/o7" --reps 3 --budget 1.5 --tasks xlsx_edit,docx_tracked,invoices_fx,docx_mailmerge,xlsx_budget,pptx_chart,pdf_report
run $B3 --tasks-module testkit/bench3/public/decks.py --out "$OUT/decks" --reps 3 --budget 1.5 --tasks deck_read,deck_edit,deck_add,deck_reorder,deck_chart
run $B3 --tasks-module testkit/bench3/public/spreadsheetbench.py --out "$OUT/sb" --reps 3 --budget 1.0 --tasks sb-41969,sb-39515,sb-56921,sb-269-43,sb-280-17,sb-374-31
run $B3 --tasks-module testkit/bench3/public/officebench.py --out "$OUT/ob" --reps 3 --budget 1.0 --tasks ob-1-15-2,ob-2-23-0,ob-1-11-0,ob-1-19-3

# Coding (code) and data: the 52-task eval and DABench, 2 runs per task, every agent Auto can pick for code.
run python3 testkit/loop/bench.py --suites v2_eval --arms routed,codex,pi,hermes --repeats 2 \
    --out "$OUT/code" --parallel 3 --timeout 600 --budget 7 --meter-port 8787
run python3 testkit/loop/bench.py --suites dabench --arms routed,codex,pi,hermes --repeats 2 \
    --out "$OUT/data" --parallel 3 --timeout 600 --budget 2 --meter-port 8788

# Tables: paired 95% intervals against Codex (losses printed like wins).
if [[ $DRY == 0 ]]; then
  {
    echo "# P2 remeasure ($(date +%Y-%m-%d), $(git rev-parse --short HEAD), $MH_MODEL)"
    echo
    python3 testkit/release_table.py --a mp-work Office-7="$OUT/o7/results.jsonl" Decks="$OUT/decks/results.jsonl" \
        SpreadsheetBench="$OUT/sb/results.jsonl" OfficeBench="$OUT/ob/results.jsonl"
    echo
    python3 testkit/release_table.py --a routed "V2 eval"="$OUT/code/results.jsonl" DABench="$OUT/data/results.jsonl"
    echo
    python3 testkit/loop/routing_fit.py "$OUT/code" "$OUT/data"
  } | tee "$OUT/REPORT.md"
fi
