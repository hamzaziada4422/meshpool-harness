#!/bin/bash
# install.sh --app on a real Mac, with the public release: a first install, one over an app that is there, one after an
# install that was cut off, one whose new app macOS does not open, and two at once. Only on a machine that is thrown away.
set -u
D="$HOME/try apps"; mkdir -p "$D"; export MESHPOOL_APP_DIR="$D"
bad=0
say() { printf '\n== %s\n' "$*"; }
check() { if eval "$2"; then echo "  ok: $1"; else echo "  RED: $1"; bad=1; ls -la "$D"; fi; }
app() { ls -1 "$D" | grep -ix 'meshpool.app' | head -1; }
quit() { pkill -f "$D/" 2>/dev/null; sleep 4; pkill -9 -f "$D/" 2>/dev/null; sleep 1; }
version() { /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$1/Contents/Info.plist"; }
echo "macOS $(sw_vers -productVersion) $(uname -m), sh: $(/bin/sh --version 2>&1 | head -1)"

say "1. a first install"
sh ./install.sh --app; rc=$?
check "ends well" '[ $rc = 0 ]'
check "the app is there" '[ -d "$D/$(app)" ]'
check "its signature holds" 'codesign --verify --deep --strict "$D/$(app)"'
sleep 25
check "it runs" 'pgrep -f "$D/" >/dev/null'
check "nothing else is left" '[ "$(ls -A1 "$D" | wc -l | tr -d " ")" = 1 ]'
V=$(version "$D/$(app)"); echo "  version $V"

say "2. over an app that is there and runs"
touch "$D/$(app)/old-one"
sh ./install.sh --app; rc=$?
check "ends well" '[ $rc = 0 ]'
check "the new app is in place" '[ -d "$D/$(app)" ] && [ ! -e "$D/$(app)/old-one" ]'
sleep 25
check "it runs" 'pgrep -f "$D/" >/dev/null'
quit

say "3. after an install that was cut off between its two renames"
A=$(app); mv "$D/$A" "$D/$A.previous"; mkdir "$D/.$A.new.1"; printf '999999\n' > "$D/.meshpool.installing"
sh ./install.sh --app > cut.txt 2>&1; rc=$?; cat cut.txt
check "ends well" '[ $rc = 0 ]'
check "says that the earlier app is back" 'grep -q "Your earlier app is back" cut.txt'
check "the app is there" '[ -d "$D/$(app)/Contents" ]'
check "no half copy and no lock is left" '[ ! -e "$D/.$A.new.1" ] && [ ! -e "$D/.meshpool.installing" ]'
quit

say "4. macOS does not open the new app"
touch "$D/$(app)/old-one"; mkdir -p stub; printf '#!/bin/sh\nexit 1\n' > stub/open; chmod +x stub/open
PATH="$PWD/stub:$PATH" sh ./install.sh --app > refused.txt 2>&1; rc=$?; cat refused.txt
check "says so" '[ $rc != 0 ] && grep -q "was put back" refused.txt'
check "the old app is back" '[ -e "$D/$(app)/old-one" ] && [ ! -e "$D/$(app).previous" ]'

say "5. two at once"
sh ./install.sh --app > one.txt 2>&1 & P1=$!
sleep 2; sh ./install.sh --app > two.txt 2>&1; r2=$?; wait $P1; r1=$?
echo "  ended with $r1 and $r2"; tail -3 two.txt
check "one installs, the other says that one is running" '[ $r1 = 0 ] && [ $r2 != 0 ] && grep -q "Another install" two.txt'
check "one app, not one inside the other" '[ -d "$D/$(app)/Contents" ] && [ ! -e "$D/$(app)/$(app)" ]'
quit

say "6. a copy that is stopped in the middle (Ctrl+C)"
touch "$D/$(app)/old-one"
sh ./install.sh --app > stopped.txt 2>&1 & P=$!
for i in $(seq 1 600); do ls -A1 "$D" | grep -q '\.new\.' && break; sleep 0.2; done
kill -TERM $P; wait $P; echo "  ended with $?"
check "the old app is there, nothing else" '[ -e "$D/$(app)/old-one" ] && [ "$(ls -A1 "$D" | wc -l | tr -d " ")" = 1 ]'

exit $bad
