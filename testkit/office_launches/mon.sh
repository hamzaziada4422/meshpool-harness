#!/bin/bash
OUT=$1; : > $OUT.raw; : > $OUT.new; declare -A SEEN
while [ ! -f $OUT.stop ]; do
  P=$(pgrep -x soffice.bin | tr '\n' ' '); echo "$(date +%s.%N) $P" >> $OUT.raw
  for p in $P; do if [ -z "${SEEN[$p]}" ]; then SEEN[$p]=1
     { echo "NEW $p $(date +%s.%N) $(tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | cut -c1-200)"; q=$p
       for i in 1 2 3 4 5 6; do q=$(awk '{print $4}' /proc/$q/stat 2>/dev/null); [ -z "$q" -o "$q" = 1 -o "$q" = 0 ] && break; echo "   ^ $q $(tr '\0' ' ' </proc/$q/cmdline 2>/dev/null | cut -c1-220)"; done; } >> $OUT.new
  fi; done; sleep 0.1; done
python3 - "$OUT" <<'PY'
import sys
o=sys.argv[1]; pids=set(); peak=0
for ln in open(o+".raw"):
    p=ln.split()[1:]; pids|=set(p); peak=max(peak,len(p))
open(o,"w").write(f"distinct_soffice_bin_pids={len(pids)} peak_concurrent={peak}\n")
PY
