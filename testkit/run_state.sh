#!/bin/bash
# How a pytest -q run stands, from its whole log and not from its last lines: how far it is, and how many tests failed so far.
#     testkit/run_state.sh LOG [LOG ...]
for f in "$@"; do
  awk -v f="$f" '/^[.sFExX]+ *(\[ *[0-9]+%\])?$/ { x += gsub(/F/, "F", $1); e += gsub(/E/, "E", $1); if (match($0, /[0-9]+%/)) p = substr($0, RSTART, RLENGTH) }
    / in [0-9.]+s/ { last = $0 } END { printf "%s: %s, %d failed, %d errors%s\n", f, p ? p : "0%", x, e, last ? " | finished: " last : "" }' "$f"
done
