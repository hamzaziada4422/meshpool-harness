#!/bin/bash
# heavy.sh CMD...: run CMD when one of HEAVY_SLOTS places is free, so many agents share one computer.
D=/tmp/mp-heavy; mkdir -p "$D"; N="${HEAVY_SLOTS:-4}"
while :; do
  for i in $(seq 1 "$N"); do
    if mkdir "$D/$i" 2>/dev/null; then
      echo $$ > "$D/$i/pid"; trap 'rm -rf "$D/$i"' EXIT; "$@"; exit $?
    fi
    p="$(cat "$D/$i/pid" 2>/dev/null)"
    [ -n "$p" ] && ! kill -0 "$p" 2>/dev/null && rm -rf "$D/$i"
  done
  sleep 2
done
