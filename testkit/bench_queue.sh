#!/bin/bash
# One detached overnight driver for the Mac (start it once: nohup caffeinate -dimsu bash testkit/bench_queue.sh &).
# It polls testkit/queue/next.txt on the emfadz branch for run specs, so runs are queued by pushing, with no session calls.
# One spec per line:  <script> <args...>   e.g.  dcf_round.sh r15c-edita-engine edita 3.5 3.5
# A line is run once (its id, the first argument after the script, goes into the done list). Before each run: pull the branch,
# clean up (needs 5 GB free). At most one run at a time here; the deck queue uses its own driver.
set -u
BRANCH="claude/project-thread-emfadz"; TOOLS="${BENCH_TOOLS:-$HOME/harvey/bench-tools}"
DONE="$HOME/harvey/.bench_queue_done"; touch "$DONE"
while true; do
  git -C "$TOOLS" pull -q --no-rebase origin "$BRANCH" 2>/dev/null
  bash "$TOOLS/testkit/bench_cleanup.sh" --need-gb 5 2>/dev/null
  line="$(grep -vE '^\s*(#|$)' "$TOOLS/testkit/queue/next.txt" 2>/dev/null | while read -r l; do id="$(echo "$l" | awk '{print $2}')"; grep -qx "$id" "$DONE" || { echo "$l"; break; }; done)"
  if [ -n "$line" ]; then
    id="$(echo "$line" | awk '{print $2}')"; echo "$id" >> "$DONE"
    BENCH_ANTHROPIC=1 bash "$TOOLS/testkit/$(echo "$line" | awk '{print $1}')" $(echo "$line" | cut -d' ' -f2-) >> "$HOME/harvey/.bench_queue.log" 2>&1
  else
    sleep 120
  fi
done
