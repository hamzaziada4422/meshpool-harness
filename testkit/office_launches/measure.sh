#!/bin/bash
# usage: measure.sh NAME RESIDENT(0|1|"") -- command...
# Runs the command with the logging soffice (shim/soffice) and a process monitor, then prints launches, distinct
# soffice.bin processes, peak concurrency and wall time. Each run gets its own MESHPOOL_HOME under $OUT (default
# ./office-launch-runs). Linux only (reads /proc).
HERE=$(cd "$(dirname "$0")" && pwd); APP=$(cd "$HERE/../../app" && pwd); OUT=${OUT:-$PWD/office-launch-runs}
NAME=$1; RES=$2; shift 3
D=$OUT/$NAME; rm -rf "$D"; mkdir -p "$D/home" "$D/work"
REAL=${MH_REAL_SOFFICE:-/usr/lib/libreoffice/program/soffice}
SHIM=$D/shim; mkdir -p "$SHIM"; cp "$HERE/shim/soffice" "$SHIM/"; ln -sf "$(dirname "$REAL")/soffice.bin" "$SHIM/soffice.bin"
export MH_SHIM_LOG=$D/launches.log MH_SOFFICE=$SHIM/soffice MH_REAL_SOFFICE=$REAL
export PYTHONPATH=$APP MESHPOOL_HOME=$D/home MH_OFFICE_JOB=$NAME
[ -n "$RES" ] && export MH_LO_RESIDENT=$RES
touch "$D/launches.log"
"$HERE/mon.sh" "$D/procs" >/dev/null 2>&1 & MON=$!
T0=$(date +%s.%N)
( cd "$D/work" && "$@" ) > "$D/out.txt" 2>&1; RC=$?
T1=$(date +%s.%N)
touch "$D/procs.stop"; wait $MON
python3 -m meshpool_harness.office_runtime status > "$D/status.json" 2>/dev/null
python3 -m meshpool_harness.office_runtime stop >/dev/null 2>&1
echo "[$NAME] rc=$RC wall=$(python3 -c "print(round($T1-$T0,1))")s launches=$(grep -c 'args=' "$D/launches.log") accept=$(grep -c -- '--accept' "$D/launches.log") convert_to=$(grep -c -- '--convert-to' "$D/launches.log") $(cat "$D/procs")"
