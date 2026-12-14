#!/bin/bash
# Collect what is needed to diagnose LibreOffice crashes, the Dock icon and lost engine jobs on a Mac.
# Usage: bash collect_logs.sh [days]   (default 3). Writes ~/Downloads/meshpool-logs-<time>.zip.
# Takes logs, crash reports and job records only: no settings, keys, chats or the user's files.
# Crash reports of other apps in the same days come along: they say which program crashed, nothing about your files.
set -u
DAYS="${1:-3}"
OUT="$HOME/Downloads/meshpool-logs-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT/crash-reports" "$OUT/meshpool" "$OUT/jobs"

# 1. Every macOS crash, hang and kill report of the last days: LibreOffice, Python, Chromium, git, node, meshpool and
#    anything else that put a "quit unexpectedly" prompt on the screen. summary.txt counts them by program and path.
for d in "$HOME/Library/Logs/DiagnosticReports" "$HOME/Library/Logs/DiagnosticReports/Retired" \
         /Library/Logs/DiagnosticReports; do
  [ -d "$d" ] && find "$d" -maxdepth 1 -type f -mtime -"$DAYS" \( -name '*.ips' -o -name '*.crash' -o -name '*.hang' \
    -o -name '*.diag' -o -name '*.spin' \) -exec cp {} "$OUT/crash-reports/" \; 2>/dev/null
done
{
  echo "crash reports by program:"
  ls "$OUT/crash-reports" | sed -E 's/[-_][0-9]{4}-[0-9]{2}-[0-9]{2}.*//' | sort | uniq -c | sort -rn
  echo; echo "by executable path:"
  grep -ho '"procPath" *: *"[^"]*"' "$OUT/crash-reports"/*.ips 2>/dev/null | sed 's/.*: *//' | sort | uniq -c | sort -rn
  echo; echo "by exception:"
  grep -ho '"type" *: *"EXC_[A-Z_]*"\|"signal" *: *"SIG[A-Z]*"' "$OUT/crash-reports"/*.ips 2>/dev/null | sort | uniq -c | sort -rn
} > "$OUT/summary.txt" 2>&1

# 2. meshpool's own logs and job records (both spellings of the data folder)
for H in "$HOME/Library/Application Support/Meshpool" "$HOME/Library/Application Support/meshpool"; do
  [ -d "$H/runs" ] || continue
  R="$H/runs"
  cp "$R"/*.log "$OUT/meshpool/" 2>/dev/null
  [ -d "$R/logs" ] && find "$R/logs" -type f -mtime -"$DAYS" \( -name '*.jsonl' -o -name '*.log' \) \
    -exec cp {} "$OUT/meshpool/" \; 2>/dev/null
  find "$R" -path '*office-jobs*' -type f -mtime -"$DAYS" \( -name job.json -o -name timeline.json \
    -o -name delivered.json -o -name '*.log' \) 2>/dev/null | while read -r f; do
      j=$(basename "$(dirname "$f")"); mkdir -p "$OUT/jobs/$j"; cp "$f" "$OUT/jobs/$j/"; done
done

# 3. The system log: LibreOffice crashes, macOS killing it, and the crash reporter
log show --last "${DAYS}d" --style compact --predicate \
  'process == "soffice" OR process == "soffice.bin" OR process == "oosplash" OR
   (process == "ReportCrash" AND eventMessage CONTAINS[c] "office") OR
   eventMessage CONTAINS[c] "soffice" OR eventMessage CONTAINS[c] "LibreOffice"' \
  > "$OUT/system-log.txt" 2>&1

# 4. The bundled LibreOffice as installed: version, signature, Dock setting, document claims
APP=$(ls -d /Applications/meshpool.app /Applications/Meshpool.app "$HOME/Applications/meshpool.app" 2>/dev/null | head -1)
{
  echo "app: ${APP:-not found}"; sw_vers; sysctl -n machdep.cpu.brand_string hw.memsize
  if [ -n "$APP" ]; then
    /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist"
    LO=$(find "$APP/Contents" -maxdepth 6 -type d -path '*vendor/libreoffice/LibreOffice.app' 2>/dev/null | head -1)
    echo "bundled LibreOffice: ${LO:-not found}"
    if [ -n "$LO" ]; then
      echo "LSUIElement: $(/usr/libexec/PlistBuddy -c 'Print :LSUIElement' "$LO/Contents/Info.plist" 2>&1)"
      echo "document types claimed: $(/usr/libexec/PlistBuddy -c 'Print :CFBundleDocumentTypes' "$LO/Contents/Info.plist" 2>/dev/null | grep -c CFBundleTypeName)"
      codesign --verify --deep --strict "$LO" 2>&1 && echo "signature ok"
      xattr -l "$LO" 2>&1 | head -5
    fi
  fi
  echo "--- LibreOffice registered with macOS:"
  /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -dump 2>/dev/null \
    | grep -i 'path:.*LibreOffice.app' | sort -u
  echo "--- LibreOffice running now:"; ps -axo pid,ppid,etime,rss,command | grep -i '[s]office' | cut -c1-300
} > "$OUT/environment.txt" 2>&1

cd "$(dirname "$OUT")" && zip -qr "$(basename "$OUT").zip" "$(basename "$OUT")" && rm -rf "$OUT"
echo "Saved: $OUT.zip"
echo "Crash reports: $(unzip -l "$OUT.zip" | grep -c crash-reports/.) | jobs: $(unzip -l "$OUT.zip" | grep -c 'job.json')"
