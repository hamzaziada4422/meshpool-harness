#!/bin/bash
# heavy.sh CMD...: run CMD when one of HEAVY_SLOTS places is free, so many agents share one computer. First come, first
# served: each waits behind those that asked before it, and a waiter or holder that died is passed over.
D=/tmp/mp-heavy; mkdir -p "$D/q"; N="${HEAVY_SLOTS:-4}"
T="$D/q/$(date +%s%N).$$"; : > "$T"; trap 'rm -f "$T"' EXIT; trap 'exit 130' INT TERM
alive() { [ -n "$1" ] && kill -0 "$1" 2>/dev/null; }
while :; do
  for f in "$D"/q/*; do alive "${f##*.}" || rm -f "$f"; done
  if [ "$(ls "$D/q" | sort -n | head -1)" = "${T##*/}" ]; then
    for i in $(seq 1 "$N"); do
      if mkdir "$D/$i" 2>/dev/null; then
        echo $$ > "$D/$i/pid"; rm -f "$T"; trap 'rm -rf "$D/$i"' EXIT; "$@"; exit $?
      fi
      p="$(cat "$D/$i/pid" 2>/dev/null)"
      [ -n "$p" ] && ! alive "$p" && rm -rf "$D/$i"
    done
  fi
  sleep 1
done
