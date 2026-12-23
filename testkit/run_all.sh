#!/bin/bash
# Run every consumer-journey suite against local apps and the mock model (no paid calls). See testkit/JOURNEYS.md.
# Usage: testkit/run_all.sh QA_DIR PYTHON
# QA_DIR gets fakehome/ (importer fixtures) and proj-src/ (file fixtures) from make_fixtures.py when it has none, and
# one run-HHMMSS/ folder of results per run. Prints one line per suite and exits 1 when a suite failed, crashed or
# never ran. For work on the kit itself: ONLY="journeys intr" runs those suites (the others still count as failed),
# KEEP=1 leaves the apps running, SUITE_TIMEOUT is the seconds one suite may take (default 5400).
set -u
[ $# -ge 2 ] || { echo "Usage: testkit/run_all.sh QA_DIR PYTHON" >&2; exit 2; }
mkdir -p "$1"; Q="$(cd "$1" && pwd)"; PY="$2"; R="$(cd "$(dirname "$0")/.." && pwd -P)"
OUT="$Q/run-$(date +%H%M%S)"; mkdir -p "$OUT/ui"
SUITES="e2e_full journeys ui_crawl about intr modes v24 midrun crawl_all stop_check jitter scroll_chromium scroll_webkit smooth overlap update_flow"
die() { echo "run_all: $*" >&2; exit 2; }

. "$R/testkit/no_paid_calls.sh"        # accounts out of the environment, and no way to any address but this computer
export MH_ALLOW_SYSTEM_SOFFICE=1      # a source checkout has no LibreOffice of its own (previews of Office files)

# ---------- what the run needs, checked first: a missing tool must not look like a failed app ----------
"$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); import meshpool_harness.ui.server' "$R/app" > "$OUT/preflight.log" 2>&1 \
  || die "$PY cannot import the app; install app/requirements.txt into it ($OUT/preflight.log)"
for t in node git curl pgrep; do command -v "$t" > /dev/null || die "$t is not installed"; done
# Node's Playwright and Python's can be different versions, each with its own Chromium: use the first folder Node's works with
NODE_PW=none
for d in "${PLAYWRIGHT_BROWSERS_PATH-}" "" /opt/pw-browsers; do
  (cd "$R/testkit" && PLAYWRIGHT_BROWSERS_PATH="$d" node -e 'require("playwright").chromium.launch().then(b => b.close()).catch(e => { console.log(e.message); process.exit(1); })') >> "$OUT/preflight.log" 2>&1 && { NODE_PW="$d"; break; }
done
[ "$NODE_PW" != none ] || die "Node's Playwright cannot start Chromium: in testkit/, npm i playwright && npx playwright install chromium webkit ($OUT/preflight.log)"
NODE="env PLAYWRIGHT_BROWSERS_PATH=$NODE_PW node"
[ -d "$Q/fakehome" ] && [ -d "$Q/proj-src" ] || "$PY" "$R/testkit/make_fixtures.py" "$Q" || die "could not make the fixtures in $Q"
# The UI scripts use /tmp/proj1 and /tmp/proj2. They are replaced only when this script made them (the marker file),
# so an unrelated folder of the same name is never deleted.
for d in /tmp/proj1 /tmp/proj2; do
  if [ -e "$d" ] && [ ! -f "$d/.meshpool-testkit" ]; then die "$d exists and was not made by run_all.sh; move it and run again"; fi
done

# ---------- stop what an earlier run left, and nothing else ----------
# Never a meshpool the developer has open on a port in the 879x range (PA-skills-minor: this used to be pkill -f
# "... ui --port 879"). Two ways in: the ids in $Q/run_all.pids, and apps on ports 8790 to 8799 whose working folder
# is this checkout's app/ (a run that crashed, or one with another QA_DIR).
PIDS="$Q/run_all.pids"
cwd_of() { if [ -d /proc/self ]; then readlink "/proc/$1/cwd" 2>/dev/null; else lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p'; fi; }
kit_process() {  # pid: does its command line look like something this script starts, from this checkout?
  local a; a="$(ps -ww -p "$1" -o args= 2>/dev/null)" || return 1    # -ww: whole, also where COLUMNS is set
  case "$(cwd_of "$1")" in
    "$R/app") echo "$a" | grep -qE 'meshpool_harness ui --port 879[0-9]( |$)' ;;
    "$R") echo "$a" | grep -qE 'testkit/(mock_llm|mock_llm_long|mock_mcp_http|mock_signin)\.py [0-9]+( |$)' ;;
    *) return 1 ;;
  esac
}
stop_pids() {  # pid...: ask, then insist after 10 s
  local p i; [ $# -gt 0 ] || return 0
  kill "$@" 2>/dev/null
  for p in "$@"; do for i in $(seq 1 40); do kill -0 "$p" 2>/dev/null || continue 2; sleep 0.25; done; kill -9 "$p" 2>/dev/null; done
}
stop_kit() {
  local p list=""
  [ -f "$PIDS" ] || return 0
  while read -r p; do kit_process "$p" && list="$list $p"; done < "$PIDS"
  stop_pids $list; rm -f "$PIDS"
}
STALE=""; for p in $(pgrep -f 'meshpool_harness ui --port 879[0-9]'); do kit_process "$p" && STALE="$STALE $p"; done
[ -z "$STALE" ] || echo "run_all: stopping apps an earlier run left:$STALE"
stop_pids $STALE; stop_kit
"$PY" - 8791 8792 8794 8796 8797 8798 8799 8911 8912 8977 <<'PYEOF' || die "free those ports and run again"
import socket, sys
busy = []
for p in sys.argv[1:]:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", int(p)))
        except OSError:
            busy.append(p)
if busy:
    print("run_all: in use by something this kit did not start: port " + ", ".join(busy), file=sys.stderr)
sys.exit(1 if busy else 0)
PYEOF
finish() { local rc=$?; [ "${KEEP:-}" = 1 ] || stop_kit; exit $rc; }
trap finish EXIT; trap 'exit 130' INT TERM

# ---------- the mock services and the apps ----------
mock() {  # name script port args...
  local name="$1" script="$2"; shift 2
  (cd "$R" && exec nohup "$PY" "testkit/$script" "$@" > "$OUT/$name.log" 2>&1) & echo $! >> "$PIDS"
}
mock mock mock_llm.py 8911 "$OUT/mock.jsonl"
mock mock_long mock_llm_long.py 8912 "$OUT/mock_long.jsonl"
mock mock_mcp mock_mcp_http.py 8977
mock mock_signin mock_signin.py 8794
cp -r "$Q/fakehome" "$OUT/fakehome"            # each run starts from the clean copy: the apps write into their HOME
config() { mkdir -p "$1"; printf 'MESHPOOL_BASE_URL=http://127.0.0.1:%s/v1\nMESHPOOL_API_KEY=test-key-1234\n' "$2" > "$1/meshpool.config"; }
start() {  # port home extra-env...
  local port="$1" home="$2"; shift 2; mkdir -p "$home"
  # MH_UI_OPEN_PAGE=1: a throwaway test app, so the browser scripts open its page without the launch key (audit B10)
  (cd "$R/app" && exec env HOME="$OUT/fakehome" MESHPOOL_HOME="$home" MH_BROWSER_HEADLESS=1 MH_UI_OPEN_PAGE=1 "$@" \
     nohup "$PY" -m meshpool_harness ui --port "$port" --no-browser > "$OUT/app-$port.log" 2>&1) & echo $! >> "$PIDS"
}
config "$OUT/home-main" 8911; config "$OUT/home-code" 8911; config "$OUT/home-heavy" 8912
for s in seed_heavy synth_long_session seed_memory seed_overlap; do
  (cd "$R" && HOME="$OUT/fakehome" "$PY" "testkit/$s.py" "$OUT/home-heavy") > "$OUT/$s.log" 2>&1 || die "$s.py failed ($OUT/$s.log)"
done
# stop_check fetches a slow local page. BROWSER=true: e2e_full opens the sign-in page itself; with a real browser here
# too, whichever came second found the one-time link used up ("This sign-in link expired")
start 8799 "$OUT/home-main" MH_ALLOW_PRIVATE_FETCH=1 BROWSER=true
# a fresh install: no key, so it shows the sign-in screen, pointed at the stand-in sign-in service. The mock's address is
# saved, not only in the environment: the app drops an address from the environment when it saves settings, and the check
# of the key after the sign-in then went to the real server.
# BROWSER=true: "opening the browser" does nothing; ui_crawl.js opens the sign-in page itself
mkdir -p "$OUT/home-fresh"; echo 'MESHPOOL_BASE_URL=http://127.0.0.1:8911/v1' > "$OUT/home-fresh/meshpool.config"
start 8798 "$OUT/home-fresh" BROWSER=true MH_SIGNIN_CLIENT_ID=meshpool-desktop \
  MH_SIGNIN_AUTHORIZE_URL=http://127.0.0.1:8794/authorize MH_SIGNIN_TOKEN_URL=http://127.0.0.1:8794/token
# probe is a tool of the meshpool engine style; the default code style (Codex) does not offer it
start 8797 "$OUT/home-code" MH_OBSERVE=1 MH_ENGINE_STYLE=meshpool
start 8796 "$OUT/home-heavy" MH_LEARN=0
for port in 8796 8797 8798 8799; do
  up=""; for i in $(seq 1 240); do curl -s -o /dev/null "http://127.0.0.1:$port/" && { up=1; break; }; sleep 0.5; done
  [ -n "$up" ] || { tail -5 "$OUT/app-$port.log" >&2; die "the app on port $port did not start ($OUT/app-$port.log)"; }
done
cp -r "$Q/proj-src" "$OUT/proj"
for d in /tmp/proj1 /tmp/proj2; do rm -rf "$d"; mkdir -p "$d"; : > "$d/.meshpool-testkit"; printf 'def add(a, b):\n    return a + b\n' > "$d/calc.py"
  (cd "$d" && git init -q && git add -A && git -c user.email=t@t -c user.name=t commit -qm init); done
cd "$R/testkit"
"$PY" - <<PYEOF || die "could not add the test projects"
import json, urllib.request
from ui_token import token
B = "http://127.0.0.1:8799"; tok = token(B)
for p in ("/tmp/proj1", "/tmp/proj2"):
    urllib.request.urlopen(urllib.request.Request(B + "/api/projects", data=json.dumps({"action": "add", "path": p}).encode(),
                           headers={"X-Meshpool-Token": tok, "Content-Type": "application/json"}))
PYEOF

# ---------- the suites: each leaves NAME.txt and NAME.rc, which run_summary.py judges ----------
LIMIT="$(command -v timeout || command -v gtimeout || true)"
suite() {  # name command...
  local name="$1"; shift
  case " ${ONLY:-$SUITES} " in *" $name "*) ;; *) return 0 ;; esac
  mkdir -p "$OUT/ui/$name"; echo "$(date +%T) $name"
  ${LIMIT:+"$LIMIT" -k 30 "${SUITE_TIMEOUT:-5400}"} "$@" > "$OUT/$name.txt" 2>&1; echo $? > "$OUT/$name.rc"
}
for i in 1 2 3 4 5 6; do mkdir -p "$OUT/jp$i"; done
suite e2e_full "$PY" e2e_full.py "$OUT/proj" "$OUT/fakehome"
suite journeys "$PY" journeys.py "$OUT/proj" 8797
suite ui_crawl $NODE ui_crawl.js "$OUT/ui/ui_crawl" 8798 8799
suite about $NODE about.js "$OUT/ui/about/about.png"
for f in intr modes v24; do suite $f $NODE $f.js "$OUT/ui/$f"; done
suite midrun $NODE midrun.js 8799 /tmp/proj1
suite crawl_all $NODE crawl_all.js "$OUT/ui/crawl_all" 8799 /tmp/proj2
suite stop_check "$PY" stop_check.py /tmp/proj1
suite jitter $NODE jitter.js 8799 /tmp/proj2 "$OUT"/jp{1..6}
suite scroll_chromium $NODE scroll_audit.js 8796 "$OUT/scroll_chromium.json"
suite scroll_webkit env ENGINE=webkit $NODE scroll_audit.js 8796 "$OUT/scroll_webkit.json"
suite smooth $NODE smooth_audit.js 8796 "$OUT/smooth.json"
suite overlap env SIZES=1440x900,800x600 THEMES=light $NODE overlap_audit.js 8796 "$OUT/overlap.json"
suite update_flow env PLAYWRIGHT_BROWSERS_PATH="$NODE_PW" bash update_flow.sh "$OUT/update" "$PY"
"$PY" run_summary.py "$OUT" $SUITES
