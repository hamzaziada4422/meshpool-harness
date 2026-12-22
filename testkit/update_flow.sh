#!/bin/bash
# The in-app update, end to end through the real UI: an older install sees the update bar, updates from a release,
# restarts, and comes back on the new version. A local server stands in for GitHub. Usage: update_flow.sh WORKDIR PYTHON
# WORKDIR is a new or empty folder. Uses ports 8791 (the release server) and 8792 (the app), and the mock model on 8911.
set -u
mkdir -p "$1"; W="$(cd "$1" && pwd -P)"; PY="$2"; R="$(cd "$(dirname "$0")/.." && pwd)"
. "$R/testkit/no_paid_calls.sh"
[ -z "$(ls -A "$W")" ] || { echo "update_flow: $W is not empty; give it a new folder" >&2; exit 2; }
mkdir -p "$W/inst" "$W/rel/meshpool-harness-0.2.0/app" "$W/srv" "$W/home" "$W/user"
for d in meshpool_harness engines profiles defaults; do cp -r "$R/app/$d" "$W/inst/"; cp -r "$R/app/$d" "$W/rel/meshpool-harness-0.2.0/app/"; done
cp "$R/app/requirements.txt" "$W/inst/"; cp "$R/app/requirements.txt" "$W/rel/meshpool-harness-0.2.0/app/"
version() { sed 's/__version__ = "[^"]*"/__version__ = "'"$1"'"/' "$R/app/meshpool_harness/__init__.py" > "$2/meshpool_harness/__init__.py"; }
version 0.1.0 "$W/inst"; version 0.2.0 "$W/rel/meshpool-harness-0.2.0/app"
tar czf "$W/srv/src.tgz" -C "$W/rel" meshpool-harness-0.2.0
PORT=8791
# a release as GitHub serves one: the code archive and the checksums every update is checked against
(cd "$W/srv" && "$PY" -c 'import hashlib; print(hashlib.sha256(open("src.tgz", "rb").read()).hexdigest() + "  Meshpool-src.tar.gz")' > SHA256SUMS.txt)
printf '{"tag_name":"v0.2.0","body":"Test release","html_url":"http://127.0.0.1:%s/","assets":[{"name":"Meshpool-src.tar.gz","browser_download_url":"http://127.0.0.1:%s/src.tgz"},{"name":"SHA256SUMS.txt","browser_download_url":"http://127.0.0.1:%s/SHA256SUMS.txt"}]}' $PORT $PORT $PORT > "$W/srv/latest.json"
# Stop only what this script started. Restart replaces the app with a new process, so the app is found by its folder.
cwd_of() { if [ -d /proc/self ]; then readlink "/proc/$1/cwd" 2>/dev/null; else lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p'; fi; }
SRV=""
stop() {
  local p
  for p in $(pgrep -f 'meshpool_harness.* ui .*--port 8792'); do [ "$(cwd_of "$p")" = "$W" ] && kill "$p" 2>/dev/null; done
  [ -z "$SRV" ] || kill "$SRV" 2>/dev/null
}
trap stop EXIT; trap 'exit 130' INT TERM
(cd "$W/srv" && exec nohup "$PY" -m http.server $PORT --bind 127.0.0.1 > "$W/srv.log" 2>&1) & SRV=$!
printf 'MESHPOOL_BASE_URL=http://127.0.0.1:8911/v1\nMESHPOOL_API_KEY=test-key-1234\n' > "$W/home/meshpool.config"
(cd "$W" && exec env HOME="$W/user" MESHPOOL_HOME="$W/home" MH_UI_OPEN_PAGE=1 MESHPOOL_UPDATE_API="http://127.0.0.1:$PORT/latest.json" \
  MESHPOOL_UPDATE_SRC="http://127.0.0.1:$PORT/src.tgz" PYTHONPATH="$W/inst" nohup "$PY" -m meshpool_harness ui --port 8792 --no-browser > "$W/app.log" 2>&1) &
for i in $(seq 1 120); do curl -s -o /dev/null http://127.0.0.1:8792/ && break; sleep 0.5; done
node "$R/testkit/update_flow.js" 8792 "$W"
