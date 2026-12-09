#!/bin/bash
# Shared by the DCF and deck bench scripts: free search engines rate-limit one IP, so only one run is in its RESEARCH phase at a
# time. Usage:  source research_lock.sh; research_lock_take 12   (waits up to 40 min for the lock, holds it 12 minutes, then frees it)
LOCK="${RESEARCH_LOCK:-$HOME/harvey/.research.lock}"
research_lock_take() {
  local hold="${1:-12}" waited=0
  mkdir -p "$(dirname "$LOCK")"
  while ! mkdir "$LOCK" 2>/dev/null; do
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +$((hold + 5)) 2>/dev/null)" ]; then rm -rf "$LOCK"; continue; fi   # a stale lock
    sleep 30; waited=$((waited + 30)); [ "$waited" -ge 2400 ] && break
  done
  ( sleep $((hold * 60)); rm -rf "$LOCK" ) >/dev/null 2>&1 &
}
