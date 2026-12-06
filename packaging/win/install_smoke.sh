#!/bin/bash
# Install a built Meshpool-Setup.exe silently, the way a user gets it, and smoke test what it installed: the app's own
# checks with a chat against a stand-in model, an office file and a clean quit (packaging/smoke.py), then the terminal
# command in a new Command Prompt and PowerShell (packaging/win_cli_smoke.py). Run in Git Bash on Windows, from the
# repository root: bash packaging/win/install_smoke.sh out/Meshpool-Setup.exe
# The release runs it on the Windows 11 family runner that builds the installer and on a Windows 10 family runner
# (the windows10-gate job) before anything is published.
set -uo pipefail
SETUP="${1:?the installer}"
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/meshpool_harness/__init__.py)
D="$PWD/install-test"
W=$(cygpath -w "$D")
# 0.0.21: what made `meshpool` open the desktop app: an older install folder with Meshpool.exe and this install
# folder spelled with a variable and a trailing backslash, both in front of bin on the user's Path
mkdir -p "$USERPROFILE/old-meshpool" && cp /c/Windows/System32/hostname.exe "$USERPROFILE/old-meshpool/Meshpool.exe"
MP_W="$W" powershell -NoProfile -Command '$k = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("Environment"); $cur = [string]$k.GetValue("Path", "", [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames); $k.SetValue("Path", ("%USERPROFILE%\old-meshpool;" + $env:MP_W + "\;" + $cur), [Microsoft.Win32.RegistryValueKind]::ExpandString); $k.Close()'
# Silent install in the background, so a hang shows what it is waiting on instead of timing the step out.
# Only for the installer: Git Bash would rewrite /S and /D=... as paths and the installer would open its window.
# (Not exported: the smoke test below needs Git Bash to convert the app path it passes to python.exe.)
MSYS2_ARG_CONV_EXCL="*" "$SETUP" /S "/D=$W" &
PID=$!
for i in $(seq 1 60); do
  sleep 15
  kill -0 $PID 2>/dev/null || break
  echo "-- $((i * 15))s: installer still running; programs:"
  tasklist //FI "STATUS eq RUNNING" //FO CSV //NH 2>/dev/null | grep -i -E "7z|powershell|Meshpool|cmd.exe|taskkill|conhost" | head -8 || true
  # sizes only while 7zr still unpacks: listing the folders while the installer renames them made the rename
  # fail (a fresh install rolled back, exit code 2)
  tasklist //FI "IMAGENAME eq 7zr.exe" //NH 2>/dev/null | grep -i 7zr >/dev/null || continue
  MP_W="$W" powershell -NoProfile -Command 'foreach ($d in ($env:MP_W + ".new"), $env:MP_W) { if (Test-Path $d) { "{0}: {1} MB" -f $d, [math]::Round((Get-ChildItem $d -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1MB) } }' || true
done
if kill -0 $PID 2>/dev/null; then
  echo "The installer did not finish in 15 minutes. Programs it started:"
  tasklist //FO CSV //NH | head -40
  exit 1
fi
wait $PID; echo "installer exit code: $?"
for f in Meshpool.exe "Uninstall Meshpool.exe" runtime/python.exe node/node.exe app/meshpool_harness/__init__.py \
         app/vendor/libreoffice/program/soffice.exe app/vendor/whisper/base/model.bin bin/meshpool.cmd; do
  [ -e "$D/$f" ] || { echo "missing after install: $f"; exit 1; }
done
ls "$D/app/vendor" | head -20
# set -e is off for the installer wait above, so each check stops the script itself when it fails
"$D/runtime/python.exe" packaging/smoke.py --app "$D/app" --version "$VER" || exit 1
# the terminal command in a new Command Prompt and PowerShell: meshpool, MeshPool and MESHPOOL are
# bin\meshpool.cmd (never Meshpool.exe), and the terminal app runs in a console (ConPTY) and ends with /exit
"$D/runtime/python.exe" packaging/win_cli_smoke.py "$W" || exit 1
