# Temporary: one run of mac_about.py, never longer than 100 seconds; the icon service is thawed whatever happens.
APP="$HOME/Applications/meshpool.app"
echo "== $1 $2"
"$APP/Contents/MacOS/Meshpool" -u testkit/mac_about.py "$APP" "$1-$2.png" "$2" "$1" < /dev/null > "$1-$2.txt" 2>&1 &
P=$!
for i in $(seq 100); do kill -0 $P 2>/dev/null || break; sleep 1; done
sudo -n pkill -CONT -x iconservicesd; sudo -n pkill -CONT -x iconservicesagent
kill -9 $P 2>/dev/null; cat "$1-$2.txt"
[ -f "$1-$2.png.sample" ] && awk '/Call graph/{p=1} /Thread_/{n++} p&&n==1' "$1-$2.png.sample" | sed -E 's/^ *[+! :|]*//; s/\[0x[0-9a-f]+\]//' | tail -45 | cut -c1-140; true
