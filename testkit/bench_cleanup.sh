#!/bin/bash
# Shared by the DCF and deck bench scripts. Removes finished bench folders under ~/harvey: a folder goes only when it is
# older than 30 minutes, nothing is running inside it, and its git state is fully pushed (no uncommitted files outside
# testkit/*_runs, no commits missing on origin). Never touches the real Meshpool data, a folder in use, or unpushed work.
#   bash bench_cleanup.sh            clean now
#   bash bench_cleanup.sh --need-gb 5   clean only when free space is below 5 GB
set -u
ROOT="${BENCH_ROOT:-$HOME/harvey}"
NEED=0; [ "${1:-}" = "--need-gb" ] && NEED="${2:-5}"
free_gb() { df -k "$ROOT" | awk 'NR==2 {printf "%d", $4/1048576}'; }
if [ "$NEED" != 0 ] && [ "$(free_gb)" -ge "$NEED" ]; then exit 0; fi
for d in "$ROOT"/dcf-bench-* "$ROOT"/deck-bench-* "$ROOT"/h2h-* "$ROOT"/soak-*; do
  [ -d "$d" ] || continue
  [ -n "$(find "$d" -maxdepth 0 -mmin -30 2>/dev/null)" ] && continue                 # younger than 30 minutes
  lsof +D "$d" >/dev/null 2>&1 && continue                                           # something has it open
  if [ -e "$d/.git" ]; then
    git -C "$d" fetch -q origin 2>/dev/null
    [ -n "$(git -C "$d" status --porcelain 2>/dev/null | grep -v 'testkit/.*_runs/')" ] && continue
    [ -n "$(git -C "$d" log --branches --not --remotes --oneline 2>/dev/null)" ] && continue    # unpushed commits
  fi
  rm -rf "$d"
done
# a temp home goes only when it is older than 4 hours and nothing has it open (a running bench keeps its config and slots there)
for h in "${TMPDIR:-/tmp}"/meshpool-bench-*; do
  [ -d "$h" ] || continue
  [ -n "$(find "$h" -maxdepth 0 -mmin -240 2>/dev/null)" ] && continue
  lsof +D "$h" >/dev/null 2>&1 && continue
  rm -rf "$h"
done
