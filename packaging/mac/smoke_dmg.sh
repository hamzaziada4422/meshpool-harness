#!/bin/bash
# Smoke test a Mac disk image the way a user gets it, before anything is published. Run on a Mac of the image's CPU,
# from the repository root: packaging/mac/smoke_dmg.sh dist-src/out/Meshpool.dmg
# The release runs it on every Mac build, and for the Apple silicon app (built on an Intel Mac, which cannot run it)
# on an Apple silicon machine in the mac-arm64-smoke job.
set -euo pipefail
DMG="${1:?disk image}"
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/meshpool_harness/__init__.py)
# this script's own calls of the app's python3 (smoke.py, tool_health.py ...) are not the app: like the
# launchers, they must not write bytecode into it, or the signature check at the end fails for them. The
# app's processes set this themselves; the agent's shell gets PYTHONPYCACHEPREFIX instead (config.user_env).
export PYTHONDONTWRITEBYTECODE=1
T=$(mktemp -d)
MNT=$(hdiutil attach -nobrowse -readonly "$DMG" | awk '/Volumes/{print substr($0, index($0,"/Volumes"))}')
ditto "$MNT/meshpool.app" "$T/Meshpool.app"      # the image holds meshpool.app (packaging/mac/repack.sh)
for try in 1 2 3 4; do
  if hdiutil detach -quiet "$MNT"; then break; fi
  if [ "$try" = 4 ]; then hdiutil detach -force "$MNT"; else sleep $((try * 5)); fi
done
R="$T/Meshpool.app/Contents/Resources"
echo "== $(basename "$DMG") on $(uname -m)"
# the bundled Git (packaging/mac/build_git.sh could not start it when it built the Apple silicon one on an Intel Mac)
"$R/git/bin/git" --version
"$R/python/bin/python3" packaging/smoke.py --app "$R/app" --version "$VER"
# every tool the agent can be offered, called once for real, offline (docs/dev/TOOLS_HEALTH.md)
"$R/python/bin/python3" packaging/tool_health.py --app "$R/app" --version "$VER"
# the pruned LibreOffice (packaging/lo_prune.py) must still draw a deck, recalculate a workbook and convert a document
"$R/python/bin/python3" packaging/verify_lo_prune.py "$R/app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice"
# ...and again in the environment the app really runs in: its launcher sets PYTHONHOME (and PYTHONPATH in app
# mode) for every child, which python3 called directly above does not (0.0.23: LibreOffice failed on real Macs)
PYTHONPATH="$R/app" "$T/Meshpool.app/Contents/MacOS/Meshpool" packaging/verify_lo_prune.py "$R/app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice"
# the pruned Hermes (bundled_tools.hermes_ignore) must still start its ACP adapter and finish a turn against a mock model
"$R/python/bin/python3" packaging/verify_hermes_prune.py "$R/app/vendor/hermes"
# the terminal command as a person types it after "Install the command line tool" (a link on PATH): a
# foreground job of an interactive zsh that shows its prompt, ends with /exit and Ctrl+C, and gives the shell
# back. --slow-rc: a .zshrc slower than the login-environment probe (0.0.21: "suspended (tty output)")
mkdir -p "$T/bin" && ln -sf "$R/meshpool" "$T/bin/meshpool"
PATH="$T/bin:$PATH" "$R/python/bin/python3" packaging/cli_pty_smoke.py --cmd meshpool
PATH="$T/bin:$PATH" "$R/python/bin/python3" packaging/cli_pty_smoke.py --cmd meshpool --slow-rc
# the app never writes into its own folder (audit 0.0.21, B1): after everything above ran the copied app
# (chats, the agent's shell, MCP servers, the terminal command), its signature must still verify. Without
# the Developer ID secrets the app is ad hoc-signed (repack.sh), so the check means something either way.
codesign --verify --deep --strict "$T/Meshpool.app" || {
  echo "the smoke test wrote into the app:"; codesign --verify --deep --strict -vvvv "$T/Meshpool.app" 2>&1 | head -40; exit 1; }
rm -rf "$T"
