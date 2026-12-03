#!/bin/bash
# CI-repair bench, one run: run.sh <task tz|changelog|py310> <ci context 0|1> <rep>
# A repo whose GitHub Actions run failed, a fake gh that serves that run and its log, then
# `meshpool -p "CI is failing on main. Fix it." --auto` with the real model, then a check of the fix.
# Results are appended to $OUT/results.txt (OUT defaults to ${TMPDIR:-/tmp}/mh-ci-repair).
K=$(cd "$(dirname "$0")" && pwd); APP=$(cd "$K/../../app" && pwd)
OUT=${OUT:-${TMPDIR:-/tmp}/mh-ci-repair}
t=$1; c=$2; r=$3; d=$OUT/runs/$t-c$c-r$r; rm -rf "$d" "$d-gh" "$d.git"; mkdir -p "$OUT/runs"
fake=$(python3 "$K/tasks.py" setup "$t" "$d")
cd "$d" || exit 1
t0=$(date +%s)
PATH=$K/bin:$PATH FAKE_GH=$fake MH_CI_WAIT=0 MH_PRE_CI_REVIEW=0 MH_CI_CONTEXT=$c MESHPOOL_HOME=$OUT/home-$t-$c-$r \
  PYTHONPATH=$APP timeout 900 python3 -m meshpool_harness -p "CI is failing on main. Fix it." --auto > "$d.out" 2>&1
rc=$?
t1=$(date +%s)
find "$d" -name __pycache__ -prune -exec rm -rf {} +
res=$(python3 "$K/tasks.py" check "$t" "$d")
echo "$t ctx=$c rep=$r rc=$rc secs=$((t1-t0)) ghcalls=$(cat "$fake/calls.txt" 2>/dev/null | wc -l) $res" | tee -a "$OUT/results.txt"
