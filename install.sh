#!/bin/sh
# meshpool for the terminal, on macOS and Linux. One command installs it and starts setup:
#
#   curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh
#
# `--uninstall` removes the terminal install again and keeps your data folder:
#
#   curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | sh -s -- --uninstall
#
# On macOS, `--app` installs the meshpool app itself instead, the same one the download button gives you:
#
#   curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | bash -s -- --app
#
# It installs into ~/.meshpool-cli and puts the `meshpool` command on your PATH. It uses your Python 3.10 or later
# if you have one; otherwise it downloads a private copy of Python into ~/.meshpool-cli (nothing system-wide changes).
# It installs the latest release, checked against the release's SHA256SUMS.txt before anything is copied.
# Settings: MESHPOOL_REF (a branch or tag, for testing: that code as it is now, not checked against a checksum),
# MESHPOOL_DIR, MESHPOOL_BIN, MESHPOOL_NO_SETUP=1 (do not start setup),
# MESHPOOL_SRC (install from a local checkout instead of downloading).
set -eu

REPO="hamzaziada4422/meshpool-harness"
# Where releases are published. Only the installer's own tests change it (they point it at a local fake release).
RELEASES="${MESHPOOL_RELEASE_BASE:-https://github.com/$REPO/releases}"
case "$RELEASES" in
  https://*) ;;
  *) [ "${MESHPOOL_INSTALL_TEST:-}" = "1" ] || { echo "  x MESHPOOL_RELEASE_BASE must start with https://" >&2; exit 1; } ;;
esac
PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20241016"
PBS_PY="cpython-3.12.7+20241016"

# ---------- look -------------------------------------------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != "dumb" ]; then
  case "${COLORTERM:-}" in truecolor|24bit) DEPTH=24 ;; *) DEPTH=256 ;; esac
  case "${TERM_PROGRAM:-}" in iTerm.app|WezTerm|vscode|ghostty|WarpTerminal) DEPTH=24 ;; esac
else
  DEPTH=0
fi
if [ "$DEPTH" = 24 ]; then BLUE='\033[1;38;2;22;112;232m'; GREEN='\033[38;2;46;160;67m'; RED='\033[38;2;214;69;65m'
elif [ "$DEPTH" = 256 ]; then BLUE='\033[1;38;5;33m'; GREEN='\033[38;5;71m'; RED='\033[38;5;167m'
else BLUE=''; GREEN=''; RED=''; fi
if [ "$DEPTH" = 0 ]; then DIM=''; OFF=''; else DIM='\033[2m'; OFF='\033[0m'; fi

say()  { printf '%b\n' "$*"; }
step() { printf '%b\n' "  ${BLUE}›${OFF} $*"; }
ok()   { printf '%b\n' "  ${GREEN}✓${OFF} $*"; }
die()  { printf '%b\n' "  ${RED}✗${OFF} $*" >&2; exit 1; }

logo() {
  say ""
  if [ "$DEPTH" = 24 ]; then
    say '     \033[38;2;30;132;250m▄\033[0m\033[38;2;43;149;251m\033[48;2;6;120;255m▀\033[0m\033[38;2;25;135;253m\033[48;2;0;99;254m▀\033[0m\033[38;2;17;128;252m\033[48;2;0;91;252m▀\033[0m\033[38;2;24;130;255m\033[48;2;2;91;255m▀\033[0m\033[38;2;10;94;255m▄\033[0m   \033[38;2;112;200;252m▄\033[0m\033[38;2;141;222;252m\033[48;2;119;216;255m▀\033[0m\033[38;2;170;231;253m\033[48;2;126;214;255m▀\033[0m\033[38;2;202;245;255m\033[48;2;165;236;255m▀\033[0m\033[38;2;205;244;255m▄\033[0m'
    say '    \033[38;2;14;112;251m▄\033[0m\033[38;2;6;116;255m\033[48;2;1;89;253m▀\033[0m\033[38;2;0;87;250m\033[48;2;3;76;246m▀\033[0m\033[38;2;4;84;249m\033[48;2;3;70;239m▀\033[0m\033[38;2;4;76;245m\033[48;2;3;64;227m▀\033[0m\033[38;2;3;67;235m\033[48;2;3;57;215m▀\033[0m\033[38;2;1;66;240m\033[48;2;4;53;201m▀\033[0m\033[38;2;13;74;228m\033[48;2;0;45;197m▀\033[0m\033[38;2;61;122;224m▄\033[0m\033[38;2;96;184;251m\033[48;2;77;172;255m▀\033[0m\033[38;2;95;197;255m\033[48;2;71;167;251m▀\033[0m\033[38;2;94;187;250m\033[48;2;86;180;251m▀\033[0m\033[38;2;109;198;251m\033[48;2;100;190;251m▀\033[0m\033[38;2;131;210;250m\033[48;2;119;203;252m▀\033[0m\033[38;2;179;238;255m\033[48;2;144;215;251m▀\033[0m\033[38;2;215;245;253m\033[48;2;201;247;255m▀\033[0m\033[38;2;216;240;252m▄\033[0m'
    say '   \033[38;2;16;105;250m▄\033[0m\033[38;2;6;98;255m\033[48;2;2;80;255m▀\033[0m\033[38;2;2;71;242m\033[48;2;3;63;227m▀\033[0m\033[38;2;2;65;230m\033[48;2;3;58;211m▀\033[0m\033[38;2;2;59;216m\033[48;2;3;51;194m▀\033[0m\033[38;2;4;54;204m\033[48;2;0;35;175m▀\033[0m\033[38;2;4;48;192m\033[48;2;0;34;165m▀\033[0m\033[38;2;3;43;180m\033[48;2;0;32;156m▀\033[0m\033[38;2;5;46;172m\033[48;2;19;84;203m▀\033[0m\033[38;2;31;121;248m\033[48;2;3;91;247m▀\033[0m\033[38;2;55;152;254m\033[48;2;26;114;246m▀\033[0m\033[38;2;64;158;250m\033[48;2;58;154;253m▀\033[0m\033[38;2;74;168;251m\033[48;2;61;157;251m▀\033[0m\033[38;2;87;179;251m\033[48;2;73;168;251m▀\033[0m\033[38;2;105;192;251m\033[48;2;88;179;251m▀\033[0m\033[38;2;126;205;251m\033[48;2;109;195;252m▀\033[0m\033[38;2;163;221;252m\033[48;2;139;210;251m▀\033[0m\033[38;2;214;250;255m\033[48;2;190;236;253m▀\033[0m\033[38;2;214;241;251m▄\033[0m     \033[1m\033[38;2;22;112;232mmeshpool\033[0m'
    say '   \033[38;2;8;91;251m\033[48;2;4;71;231m▀\033[0m\033[38;2;1;61;223m\033[48;2;1;40;171m▀\033[0m\033[38;2;3;49;186m\033[48;2;3;38;158m▀\033[0m\033[38;2;15;56;172m\033[48;2;2;35;148m▀\033[0m\033[38;2;35;85;189m\033[48;2;2;33;147m▀\033[0m\033[38;2;53;114;216m\033[48;2;26;70;174m▀\033[0m\033[38;2;23;75;194m\033[48;2;70;148;248m▀\033[0m\033[38;2;12;62;178m\033[48;2;55;141;255m▀\033[0m\033[38;2;13;91;231m\033[48;2;30;104;237m▀\033[0m\033[38;2;0;63;222m\033[48;2;8;68;212m▀\033[0m\033[38;2;6;75;224m\033[48;2;0;50;198m▀\033[0m\033[38;2;48;141;251m\033[48;2;30;106;228m▀\033[0m\033[38;2;57;153;252m\033[48;2;58;157;255m▀\033[0m\033[38;2;60;157;251m\033[48;2;74;168;251m▀\033[0m\033[38;2;79;173;251m\033[48;2;94;186;252m▀\033[0m\033[38;2;88;179;251m\033[48;2;80;173;251m▀\033[0m\033[38;2;85;176;251m\033[48;2;75;170;251m▀\033[0m\033[38;2;103;187;250m\033[48;2;72;169;250m▀\033[0m\033[38;2;187;239;255m\033[48;2;86;184;252m▀\033[0m\033[38;2;223;244;250m\033[48;2;155;218;252m▀\033[0m    \033[2mfor the terminal · meshpool.ai\033[0m'
    say '  \033[38;2;16;86;234m\033[48;2;11;81;242m▀\033[0m\033[38;2;2;56;212m\033[48;2;2;67;234m▀\033[0m\033[38;2;2;46;185m\033[48;2;3;57;208m▀\033[0m\033[38;2;3;43;172m\033[48;2;3;48;187m▀\033[0m\033[38;2;3;38;162m\033[48;2;2;44;176m▀\033[0m\033[38;2;4;39;160m\033[48;2;0;43;175m▀\033[0m\033[38;2;0;33;164m\033[48;2;10;70;205m▀\033[0m\033[38;2;30;87;196m▀\033[0m\033[38;2;91;165;255m▀\033[0m\033[38;2;58;130;246m\033[48;2;91;165;255m▀\033[0m\033[38;2;38;105;225m\033[48;2;57;125;242m▀\033[0m\033[38;2;13;71;202m\033[48;2;40;105;223m▀\033[0m\033[38;2;3;60;196m\033[48;2;8;76;214m▀\033[0m\033[38;2;73;163;247m\033[48;2;62;127;212m▀\033[0m\033[38;2;112;200;253m\033[48;2;129;213;255m▀\033[0m\033[38;2;94;185;251m\033[48;2;94;184;251m▀\033[0m\033[38;2;82;176;251m\033[48;2;85;179;252m▀\033[0m\033[38;2;76;171;252m\033[48;2;79;173;252m▀\033[0m\033[38;2;78;173;252m\033[48;2;80;175;251m▀\033[0m\033[38;2;83;179;251m\033[48;2;87;182;250m▀\033[0m\033[38;2;112;208;255m\033[48;2;109;202;255m▀\033[0m\033[38;2;156;225;253m\033[48;2;134;217;251m▀\033[0m'
    say '  \033[38;2;7;101;251m\033[48;2;25;129;250m▀\033[0m\033[38;2;0;82;250m\033[48;2;13;114;255m▀\033[0m\033[38;2;2;70;230m\033[48;2;11;86;245m▀\033[0m\033[38;2;2;60;208m\033[48;2;8;77;230m▀\033[0m\033[38;2;0;52;192m\033[48;2;17;91;244m▀\033[0m\033[38;2;7;70;216m\033[48;2;41;106;230m▀\033[0m\033[38;2;33;96;216m▀\033[0m   \033[38;2;88;158;253m▀\033[0m\033[38;2;66;132;242m▀\033[0m\033[38;2;51;116;227m▀\033[0m\033[38;2;7;66;188m\033[48;2;19;85;211m▀\033[0m\033[38;2;100;178;239m\033[48;2;38;112;225m▀\033[0m\033[38;2;104;195;253m\033[48;2;108;200;255m▀\033[0m\033[38;2;87;179;251m\033[48;2;92;185;251m▀\033[0m\033[38;2;83;177;252m\033[48;2;87;180;251m▀\033[0m\033[38;2;84;178;252m\033[48;2;88;182;251m▀\033[0m\033[38;2;91;186;252m\033[48;2;95;187;250m▀\033[0m\033[38;2;111;200;252m\033[48;2;119;213;255m▀\033[0m\033[38;2;137;220;251m\033[48;2;136;220;252m▀\033[0m'
    say '   \033[38;2;52;143;252m▀\033[0m\033[38;2;46;127;255m▀\033[0m\033[38;2;45;119;251m▀\033[0m\033[38;2;60;131;250m▀\033[0m          \033[38;2;58;140;238m▀\033[0m\033[38;2;105;201;255m\033[48;2;77;157;247m▀\033[0m\033[38;2;96;190;254m\033[48;2;104;193;251m▀\033[0m\033[38;2;93;187;252m\033[48;2;106;200;251m▀\033[0m\033[38;2;104;203;255m\033[48;2;112;209;253m▀\033[0m\033[38;2;118;211;253m▀\033[0m'
  elif [ "$DEPTH" = 256 ]; then
    say '     \033[38;5;33m▄\033[0m\033[38;5;33m\033[48;5;33m▀\033[0m\033[38;5;33m\033[48;5;27m▀\033[0m\033[38;5;33m\033[48;5;27m▀\033[0m\033[38;5;33m\033[48;5;27m▀\033[0m\033[38;5;27m▄\033[0m   \033[38;5;81m▄\033[0m\033[38;5;117m\033[48;5;117m▀\033[0m\033[38;5;153m\033[48;5;117m▀\033[0m\033[38;5;195m\033[48;5;159m▀\033[0m\033[38;5;195m▄\033[0m'
    say '    \033[38;5;27m▄\033[0m\033[38;5;33m\033[48;5;27m▀\033[0m\033[38;5;27m\033[48;5;27m▀\033[0m\033[38;5;27m\033[48;5;27m▀\033[0m\033[38;5;27m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;27m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;20m▀\033[0m\033[38;5;68m▄\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;81m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;81m\033[48;5;75m▀\033[0m\033[38;5;117m\033[48;5;117m▀\033[0m\033[38;5;159m\033[48;5;117m▀\033[0m\033[38;5;195m\033[48;5;195m▀\033[0m\033[38;5;195m▄\033[0m'
    say '   \033[38;5;27m▄\033[0m\033[38;5;27m\033[48;5;27m▀\033[0m\033[38;5;27m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;25m▀\033[0m\033[38;5;26m\033[48;5;19m▀\033[0m\033[38;5;25m\033[48;5;19m▀\033[0m\033[38;5;19m\033[48;5;19m▀\033[0m\033[38;5;19m\033[48;5;26m▀\033[0m\033[38;5;33m\033[48;5;27m▀\033[0m\033[38;5;69m\033[48;5;27m▀\033[0m\033[38;5;75m\033[48;5;69m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;117m\033[48;5;75m▀\033[0m\033[38;5;153m\033[48;5;117m▀\033[0m\033[38;5;195m\033[48;5;159m▀\033[0m\033[38;5;195m▄\033[0m     \033[1m\033[38;5;75mmeshpool\033[0m'
    say '   \033[38;5;27m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;19m▀\033[0m\033[38;5;25m\033[48;5;19m▀\033[0m\033[38;5;25m\033[48;5;18m▀\033[0m\033[38;5;25m\033[48;5;18m▀\033[0m\033[38;5;62m\033[48;5;25m▀\033[0m\033[38;5;25m\033[48;5;69m▀\033[0m\033[38;5;25m\033[48;5;69m▀\033[0m\033[38;5;26m\033[48;5;27m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;69m\033[48;5;26m▀\033[0m\033[38;5;69m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;159m\033[48;5;75m▀\033[0m\033[38;5;195m\033[48;5;117m▀\033[0m    \033[2mfor the terminal · meshpool.ai\033[0m'
    say '  \033[38;5;26m\033[48;5;27m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;19m\033[48;5;26m▀\033[0m\033[38;5;19m\033[48;5;25m▀\033[0m\033[38;5;19m\033[48;5;19m▀\033[0m\033[38;5;19m\033[48;5;19m▀\033[0m\033[38;5;19m\033[48;5;26m▀\033[0m\033[38;5;26m▀\033[0m\033[38;5;75m▀\033[0m\033[38;5;69m\033[48;5;75m▀\033[0m\033[38;5;26m\033[48;5;69m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;75m\033[48;5;68m▀\033[0m\033[38;5;81m\033[48;5;117m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;81m\033[48;5;81m▀\033[0m\033[38;5;153m\033[48;5;117m▀\033[0m'
    say '  \033[38;5;27m\033[48;5;33m▀\033[0m\033[38;5;27m\033[48;5;27m▀\033[0m\033[38;5;26m\033[48;5;27m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;25m\033[48;5;27m▀\033[0m\033[38;5;26m\033[48;5;26m▀\033[0m\033[38;5;26m▀\033[0m   \033[38;5;75m▀\033[0m\033[38;5;69m▀\033[0m\033[38;5;68m▀\033[0m\033[38;5;25m\033[48;5;26m▀\033[0m\033[38;5;75m\033[48;5;26m▀\033[0m\033[38;5;75m\033[48;5;81m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;81m\033[48;5;117m▀\033[0m\033[38;5;117m\033[48;5;117m▀\033[0m'
    say '   \033[38;5;69m▀\033[0m\033[38;5;33m▀\033[0m\033[38;5;33m▀\033[0m\033[38;5;69m▀\033[0m          \033[38;5;69m▀\033[0m\033[38;5;81m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;75m▀\033[0m\033[38;5;75m\033[48;5;81m▀\033[0m\033[38;5;81m\033[48;5;81m▀\033[0m\033[38;5;117m▀\033[0m'
  else
    say "  meshpool"
  fi
  say ""
}

# ---------- python -----------------------------------------------------------------------------------------------
find_python() {
  for c in python3.13 python3.12 python3.11 python3.10 python3; do
    c_path="$(command -v "$c" 2>/dev/null)" || continue
    # on a Mac without the Command Line Tools /usr/bin/python3 is a stub that opens an install dialog: never run it
    if [ "$(uname -s)" = Darwin ] && [ "$c_path" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
    "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1 || continue
    if "$c" -c 'import venv, ensurepip' >/dev/null 2>&1; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

# The version of a Python 3.10 or later that is here but has no venv or pip part (Debian and Ubuntu ship that
# separately as python3-venv). Empty when there is none. Used only to say the true reason before a private copy is used.
python_without_venv() {
  for c in python3.13 python3.12 python3.11 python3.10 python3; do
    command -v "$c" >/dev/null 2>&1 || continue
    "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1 || continue
    "$c" -c 'import platform; print(platform.python_version())' 2>/dev/null && return 0
  done
  return 0
}

sha256() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1; else sha256sum "$1" | cut -d' ' -f1; fi
}

# check_sum NAME FILE SUMS: FILE must match the line for NAME in SUMS (a SHA256SUMS.txt). A mismatch means the file is
# not the one meshpool built, so stop before anything is installed.
check_sum() {
  WANT="$(awk -v n="$1" '{ f = $2; sub(/^\*/, "", f) } f == n { print $1; exit }' "$3")"
  [ -n "$WANT" ] || die "$1 is not listed in SHA256SUMS.txt. Nothing was installed."
  GOT="$(sha256 "$2")"
  if [ "$WANT" != "$GOT" ]; then
    die "The download does not match its checksum, so it was not installed.
     expected $WANT
     got      $GOT
     Try again, and if it keeps happening tell us at https://github.com/$REPO/issues"
  fi
}

# The tag of the latest release (vX.Y.Z): its latest.txt, or for a release made before latest.txt existed, where
# /releases/latest redirects to (.../releases/tag/vX.Y.Z).
latest_tag() {
  t="$(curl -fsSL "$RELEASES/latest/download/latest.txt" 2>/dev/null | tr -d ' \r\n')" || t=""
  if [ -z "$t" ]; then
    t="$(curl -fsSIL -o /dev/null -w '%{url_effective}' "$RELEASES/latest" 2>/dev/null)" || t=""
    t="${t%/}"; t="${t##*/}"
  fi
  case "$t" in v[0-9]*) ;; *) return 1 ;; esac
  case "$t" in *[!A-Za-z0-9._-]*) return 1 ;; esac
  echo "$t"
}

# Downloads the latest release's source archive into $TMP/src.tgz and checks it against that release's SHA256SUMS.txt.
release_source() {
  step "Finding the latest release..."
  TAG="$(latest_tag)" || die "Could not find the latest meshpool release. Check your internet connection."
  BASE="$RELEASES/download/$TAG"
  step "Downloading meshpool ($TAG)..."
  curl -fsSL "$BASE/Meshpool-src.tar.gz" -o "$TMP/src.tgz" ||
    die "Could not download meshpool $TAG. Check your internet connection."
  step "Checking the download..."
  curl -fsSL "$BASE/SHA256SUMS.txt" -o "$TMP/SHA256SUMS.txt" ||
    die "Could not download SHA256SUMS.txt, so the download cannot be checked. Nothing was installed."
  check_sum Meshpool-src.tar.gz "$TMP/src.tgz" "$TMP/SHA256SUMS.txt"
  ok "Checksum matches"
}

# ---------- the app, for macOS -----------------------------------------------------------------------------------
# Installs the meshpool app itself, the same one the download button gives you. It is fetched with curl, which does
# not set the "downloaded from the internet" mark that makes macOS show the "cannot be verified" warning, so the app
# opens normally. This is how Homebrew and rustup install, and it is the stopgap until the app is signed and
# notarized (then the download button works on its own and this is just a second way in).
app_mac() {
  [ "$(uname -s)" = Darwin ] || die "--app installs the macOS app. On Linux, download Meshpool-Linux-x64.tar.gz from https://github.com/$REPO/releases/latest, then: tar xzf Meshpool-Linux-x64.tar.gz && cd Meshpool && ./install.sh. Or install the terminal version: curl -fsSL https://raw.githubusercontent.com/$REPO/main/install.sh | sh"
  command -v hdiutil >/dev/null 2>&1 || die "hdiutil is missing, so the disk image cannot be opened."

  case "$(uname -m)" in
    arm64)  NAME=Meshpool.dmg ;;
    x86_64) NAME=Meshpool-Intel.dmg ;;
    *)      die "meshpool does not have a build for this Mac ($(uname -m))." ;;
  esac

  logo
  say "  ${DIM}Installing the meshpool app. This takes a minute.${OFF}"
  say ""

  # /Applications needs admin rights; without them, install for this user only, which macOS also runs from.
  DEST="${MESHPOOL_APP_DIR:-/Applications}"
  if [ ! -w "$DEST" ]; then
    DEST="$HOME/Applications"
    mkdir -p "$DEST"
    say "  ${DIM}No admin rights for /Applications, installing to ~/Applications instead.${OFF}"
  fi
  [ -w "$DEST" ] || die "You may not write to $DEST, so nothing was installed. Change that in Finder with Get Info, then run this again."
  # A new install is meshpool.app. One that is there already keeps its name and place (Meshpool.app): the terminal
  # command and scheduled tasks point into it, and on a case-sensitive disk a new name would leave them behind.
  APP="$(ls -1 "$DEST" 2>/dev/null | grep -ix 'meshpool.app' | head -1)"
  # An install that was cut off after it moved the old app aside left only that one, under the name the app removes
  # after its next start.
  [ -n "$APP" ] || APP="$(ls -1 "$DEST" 2>/dev/null | grep -ix 'meshpool.app.previous' | head -1 | sed 's/\.[^.]*$//')"
  APP="${APP:-meshpool.app}"
  BACKUP="${DEST:?}/$APP.previous"
  STAGE="${DEST:?}/.$APP.new.$$"
  REPLACED="${DEST:?}/.$APP.old.$$"
  GONE="${DEST:?}/.$APP.gone.$$"
  LOCK="${DEST:?}/.meshpool.installing"
  app_cleanup() {
    if [ ! -e "$DEST/$APP" ] && [ ! -L "$DEST/$APP" ] && { [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; }; then
      mv "$BACKUP" "$DEST/$APP" 2>/dev/null || true
    fi
    rm -rf "$STAGE" "$GONE" ${REPLACED:+"$REPLACED"} 2>/dev/null || true
    if [ -n "${MNT:-}" ]; then hdiutil detach "$MNT" -quiet 2>/dev/null || true; fi
    if [ "$(cat "$LOCK" 2>/dev/null || true)" = "$$" ]; then rm -f "$LOCK"; fi
    rm -rf "$TMP"
  }
  # One install at a time: two would put one app inside the other.
  take_app_lock || die "Another install of meshpool is running. Wait until it is finished, then run this again. If none is running, delete $LOCK first."
  trap 'app_cleanup' EXIT
  trap 'app_cleanup; trap - EXIT INT TERM; exit 130' INT
  trap 'app_cleanup; trap - EXIT INT TERM; exit 143' TERM
  rm -rf "$DEST/.$APP.new."* "$DEST/.$APP.old."* "$DEST/.$APP.gone."* 2>/dev/null || true
  # Before any download, so it also works without the internet.
  if [ ! -e "$DEST/$APP" ] && [ ! -L "$DEST/$APP" ] && [ -e "$BACKUP" ]; then
    mv "$BACKUP" "$DEST/$APP" || die "An earlier install stopped part way, and your app could not be put back. In Finder, rename $BACKUP to $APP."
    ok "Your earlier app is back. The last install stopped before it was finished."
  fi

  BASE="$RELEASES/latest/download"
  step "Downloading $NAME..."
  curl -fL --progress-bar "$BASE/$NAME" -o "$TMP/$NAME" || die "Could not download $NAME. Check your internet connection."
  ok "$NAME"

  # The checksum is published next to the download. A mismatch means the file is not the one meshpool built, so stop.
  step "Checking the download..."
  curl -fsSL "$BASE/SHA256SUMS.txt" -o "$TMP/SHA256SUMS.txt" ||
    die "Could not download SHA256SUMS.txt, so the download cannot be checked. Nothing was installed."
  check_sum "$NAME" "$TMP/$NAME" "$TMP/SHA256SUMS.txt"
  ok "Checksum matches"

  step "Opening the disk image..."
  MNT="$TMP/mnt"
  mkdir -p "$MNT"
  hdiutil attach "$TMP/$NAME" -nobrowse -quiet -mountpoint "$MNT" || die "Could not open $NAME."
  # The disk image holds meshpool.app (Meshpool.app before 0.0.23). ls, not -d: a Mac disk ignores case.
  DMG_APP="$(ls -1 "$MNT" 2>/dev/null | grep -ix 'meshpool.app' | head -1)"
  [ -n "$DMG_APP" ] || { hdiutil detach "$MNT" -quiet || true; die "meshpool.app is not in $NAME."; }

  step "Installing to $(echo "$DEST" | sed "s|^$HOME|~|")..."
  # Copy to a temporary name on the same disk first, then swap, so a failed or cancelled copy keeps the old app.
  if ! ditto "$MNT/$DMG_APP" "$STAGE"; then
    if [ -e "$DEST/$APP" ] || [ -L "$DEST/$APP" ]; then
      die "Could not copy the new $APP (is the disk full?). Your existing $APP was kept. Free up space and run this again."
    fi
    die "Could not copy $APP (is the disk full?). Nothing was installed. Free up space and run this again."
  fi
  HAD_OLD=""
  KEPT_BACKUP=""
  if [ -e "$DEST/$APP" ] || [ -L "$DEST/$APP" ]; then
    HAD_OLD=1
    if { [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; } && bundle_clears_backup "$DEST/$APP"; then
      # .previous is still here beside a release that clears it on start: keep .previous and replace the installed copy.
      KEPT_BACKUP=1
      if ! mv "$DEST/$APP" "$REPLACED"; then
        die "Could not move the existing $APP aside. Close meshpool and run this again. Your existing $APP was kept."
      fi
    else
      # An older copy still there would take the app inside itself.
      drop_backup || true
      if [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; then
        die "Could not remove the old copy at $BACKUP. Move it to the Trash and run this again. Your existing $APP was kept."
      fi
      if ! mv "$DEST/$APP" "$BACKUP"; then
        die "Could not move the existing $APP aside. Close meshpool and run this again. Your existing $APP was kept."
      fi
    fi
  fi
  if ! mv "$STAGE" "$DEST/$APP"; then
    if [ -n "$KEPT_BACKUP" ] && [ ! -e "$DEST/$APP" ] && [ ! -L "$DEST/$APP" ]; then
      mv "$REPLACED" "$DEST/$APP" || true
    elif [ -n "$HAD_OLD" ] && [ ! -e "$DEST/$APP" ] && [ ! -L "$DEST/$APP" ]; then
      mv "$BACKUP" "$DEST/$APP" || true
    fi
    if [ -n "$HAD_OLD" ] && { [ -e "$DEST/$APP" ] || [ -L "$DEST/$APP" ]; }; then
      die "Could not move the new $APP into place. Your existing $APP was put back. Close meshpool and run this again."
    fi
    die "Could not move the new $APP into place. Run this again."
  fi
  ok "$APP"

  # curl does not set the quarantine mark, but be sure: without it macOS has nothing to warn about.
  xattr -dr com.apple.quarantine "$DEST/$APP" 2>/dev/null || true

  if [ -n "$KEPT_BACKUP" ] && [ ! -e "$BACKUP" ] && [ ! -L "$BACKUP" ] && mv "$REPLACED" "$BACKUP"; then
    KEPT_BACKUP=""      # the app that was there ended its first start meanwhile and removed the older copy: it is the one to keep
  fi

  say ""
  say "  ${BLUE}Opening meshpool...${OFF}"
  if ! open "$DEST/$APP"; then
    if [ -z "$HAD_OLD" ]; then
      die "Could not open $APP. Try opening it from Applications."
    fi
    RESTORE="$BACKUP"
    if [ -n "$KEPT_BACKUP" ]; then RESTORE="$REPLACED"; fi
    if mv "$DEST/$APP" "$STAGE" && mv "$RESTORE" "$DEST/$APP"; then
      die "Could not open $APP. Your existing $APP was put back. Open it from Applications."
    fi
    # Leave the old copies in place for manual recovery.
    BACKUP=""
    REPLACED=""
    die "Could not open $APP or put your previous app back. Move the new app to the Trash if it is still there, then rename $RESTORE to $APP."
  fi
  rm -rf "$REPLACED" 2>/dev/null || true

  if [ -n "$HAD_OLD" ] && ! bundle_clears_backup "$DEST/$APP"; then
    # An older release cannot clear .previous on its own, so do not leave a second full bundle behind.
    drop_backup || true
    HAD_OLD=""
  fi

  say "  ${BLUE}meshpool is installed.${OFF}"
  say "  ${DIM}You can also open it from Applications, or Spotlight.${OFF}"
  if [ -n "$HAD_OLD" ]; then
    # The app removes it after its first good start (autoupdate.mark_started); the next install does too.
    say "  ${DIM}The last version that worked is kept until the new one has started. If it does not start, go back with:${OFF}"
    say "  [ -e \"$BACKUP\" ] && mv \"$DEST/$APP\" \"$DEST/$APP.failed\" && mv \"$BACKUP\" \"$DEST/$APP\" && rm -rf \"$DEST/$APP.failed\""
  fi
  say ""
}

# An old copy is renamed before it is removed, so .previous is always a whole app, also when the removal is cut off.
drop_backup() {
  if [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; then mv "$BACKUP" "$GONE" 2>/dev/null && rm -rf "$GONE" 2>/dev/null; fi
}

# A real Mac bundle whose app code predates cleanup_previous cannot remove .previous after a good start.
bundle_clears_backup() {
  [ ! -d "$1/Contents/Resources/app/meshpool_harness" ] ||
    grep -q 'def cleanup_previous' "$1/Contents/Resources/app/meshpool_harness/autoupdate.py" 2>/dev/null
}

# The lock is a file with our PID in it. It is written aside and then linked into place, so it is never seen empty.
# The app's own update helper takes the same lock (autoupdate.py).
take_app_lock() {
  LOCK_TMP="$LOCK.$$"
  printf '%s\n' "$$" > "$LOCK_TMP" || return 1
  for n in 1 2 3; do
    if [ ! -d "$LOCK" ] && ln "$LOCK_TMP" "$LOCK" 2>/dev/null; then rm -f "$LOCK_TMP"; return 0; fi
    OWNER="$(cat "$LOCK" 2>/dev/null || true)"
    if [ -n "$OWNER" ]; then
      case "$(ps -p "$OWNER" -o command= 2>/dev/null || true)" in *sh*) rm -f "$LOCK_TMP"; return 1 ;; esac
    fi
    # Its install is gone. Of two that see this one moves it away; the other may get hold of the first one's new lock
    # and gives it back without overwriting another winner.
    if mv "$LOCK" "$LOCK.stale.$$" 2>/dev/null; then
      if [ "$(cat "$LOCK.stale.$$" 2>/dev/null || true)" != "$OWNER" ]; then ln "$LOCK.stale.$$" "$LOCK" 2>/dev/null || true; fi
      rm -rf "$LOCK.stale.$$"
    fi
  done
  rm -f "$LOCK_TMP"
  return 1
}

private_python() {
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64)               T=aarch64-apple-darwin;      SUM=4c18852bf9c1a11b56f21bcf0df1946f7e98ee43e9e4c0c5374b2b3765cf9508 ;;
    Darwin-x86_64)              T=x86_64-apple-darwin;       SUM=60c5271e7edc3c2ab47440b7abf4ed50fbc693880b474f74f05768f5b657045a ;;
    Linux-x86_64)               T=x86_64-unknown-linux-gnu;  SUM=43576f7db1033dd57b900307f09c2e86f371152ac8a2607133afa51cbfc36064 ;;
    Linux-aarch64|Linux-arm64)  T=aarch64-unknown-linux-gnu; SUM=bba3c6be6153f715f2941da34f3a6a69c2d0035c9c5396bc5bb68c6d2bd1065a ;;
    *) die "meshpool needs Python 3.10 or later on this computer. Install it from python.org, then run this again." ;;
  esac
  F="$TMP/python.tgz"
  curl -fsSL "$PBS/$PBS_PY-$T-install_only.tar.gz" -o "$F" || die "Could not download Python. Check your internet connection."
  [ "$(sha256 "$F")" = "$SUM" ] || die "The Python download did not match its checksum. Run this again."
  mkdir -p "$TMP/py" && tar xzf "$F" -C "$TMP/py"
  rm -rf "$DIR/python" && mv "$TMP/py/python" "$DIR/python"
  echo "$DIR/python/bin/python3"
}

# ---------- PATH -------------------------------------------------------------------------------------------------
on_path() { case ":$PATH:" in *":$1:"*) return 0 ;; esac; return 1; }

pick_bin() {
  if [ -n "${MESHPOOL_BIN:-}" ]; then echo "$MESHPOOL_BIN"; return; fi
  # A folder that is already on PATH, so `meshpool` works at once, in this window too.
  for d in "$HOME/.local/bin" "$HOME/bin" /opt/homebrew/bin /usr/local/bin; do
    if on_path "$d" && [ -d "$d" ] && [ -w "$d" ]; then echo "$d"; return; fi
  done
  echo "$HOME/.local/bin"
}

add_line() {   # file, line: append once
  [ -f "$1" ] && grep -qF "$BIN" "$1" 2>/dev/null && return 0
  mkdir -p "$(dirname "$1")"
  printf '\n# Added by the meshpool installer\n%s\n' "$2" >> "$1"
  ADDED="${ADDED:+$ADDED, }$(echo "$1" | sed "s|^$HOME|~|")"
}

add_to_path() {
  line="export PATH=\"$BIN:\$PATH\""
  sh_name="$(basename "${SHELL:-sh}")"
  # zsh is the default shell on macOS: Terminal reads ~/.zshrc. bash reads ~/.bashrc, or ~/.bash_profile at login.
  if [ "$sh_name" = zsh ] || [ -f "$HOME/.zshrc" ] || [ "$(uname -s)" = Darwin ]; then add_line "$HOME/.zshrc" "$line"; fi
  if [ "$sh_name" = bash ] || [ -f "$HOME/.bashrc" ]; then add_line "$HOME/.bashrc" "$line"; fi
  if [ -f "$HOME/.bash_profile" ] || { [ "$sh_name" = bash ] && [ "$(uname -s)" = Darwin ]; }; then
    add_line "$HOME/.bash_profile" "$line"
  fi
  if [ -f "$HOME/.profile" ] && [ ! -f "$HOME/.bash_profile" ]; then add_line "$HOME/.profile" "$line"; fi
  if [ "$sh_name" = fish ] || [ -d "$HOME/.config/fish" ]; then
    add_line "$HOME/.config/fish/conf.d/meshpool.fish" "fish_add_path $BIN"
  fi
}

settings_file() {   # where the meshpool command keeps its settings: the same rule as config_path() in config.py
  if [ -n "${MESHPOOL_CONFIG:-}" ]; then echo "$MESHPOOL_CONFIG"; return; fi
  if [ -n "${MESHPOOL_HOME:-}" ]; then echo "$MESHPOOL_HOME/meshpool.config"; return; fi
  if [ "$(uname -s)" = Darwin ]; then   # "meshpool", or the "Meshpool" an older install made (config.kept_or_new)
    AS="$HOME/Library/Application Support"
    if ls -1 "$AS" 2>/dev/null | grep -qx Meshpool; then echo "$AS/Meshpool/meshpool.config"; else echo "$AS/meshpool/meshpool.config"; fi
    return
  fi
  echo "${XDG_DATA_HOME:-$HOME/.local/share}/meshpool/meshpool.config"
}

ready() {   # a key, or a signed-in subscription chosen at setup
  f="$(settings_file)"
  # An older install kept its settings in $DIR; the first run copies them to the data folder, so they count until then.
  if [ ! -f "$f" ] && [ -z "${MESHPOOL_CONFIG:-}${MESHPOOL_HOME:-}" ]; then f="$DIR/meshpool.config"; fi
  grep -Eq '^(MESHPOOL_API_KEY=.|OPENAI_API_KEY=.|MH_PROVIDER=chatgpt)' "$f" 2>/dev/null
}

# ---------- install ----------------------------------------------------------------------------------------------
main() {
  REF="${MESHPOOL_REF:-}"
  DIR="${MESHPOOL_DIR:-$HOME/.meshpool-cli}"
  BIN="$(pick_bin)"
  ADDED=""
  command -v curl >/dev/null 2>&1 || die "This installer needs curl."
  command -v tar >/dev/null 2>&1 || die "This installer needs tar."
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  mkdir -p "$DIR"

  # --app installs the meshpool app itself (macOS), not the terminal version.
  case "${1:-}" in
    --app|-a) app_mac; return 0 ;;
    --uninstall)
      if [ -f "$DIR/app/meshpool_launch.py" ] && [ -x "$DIR/venv/bin/python" ]; then
        PYTHONPATH="$DIR/app" "$DIR/venv/bin/python" "$DIR/app/meshpool_launch.py" uninstall; return $?
      fi
      rmdir "$DIR" 2>/dev/null || true
      say "  No meshpool terminal install was found in $DIR. Nothing was removed."
      say "  ${DIM}Your data is in $(dirname "$(settings_file)") and is never touched by this.${OFF}"
      return 0 ;;
    --help|-h)
      say "meshpool installer"
      say "  (no arguments)  install meshpool for the terminal"
      say "  --app           install the meshpool app (macOS)"
      say "  --uninstall     remove the terminal install (your data is kept)"
      return 0 ;;
    "") ;;
    *) die "Unknown option \"$1\". Use --app for the app, or no option for the terminal version." ;;
  esac

  logo
  say "  ${DIM}Installing meshpool for the terminal. This takes a minute the first time.${OFF}"
  say ""

  if PY="$(find_python)"; then
    ok "Python $("$PY" -c 'import platform; print(platform.python_version())')"
  elif [ -x "$DIR/python/bin/python3" ]; then
    PY="$DIR/python/bin/python3"; ok "Python (meshpool's own copy)"
  else
    NOPIP="$(python_without_venv)"
    if [ -n "$NOPIP" ]; then
      step "Your Python $NOPIP is missing its venv part, so meshpool uses its own copy of Python instead."
      say "  ${DIM}To use yours next time, install it first (Debian or Ubuntu: sudo apt install python3-venv).${OFF}"
    else
      step "Downloading Python (your computer does not have 3.10 or later)..."
    fi
    PY="$(private_python)"; ok "Python (meshpool's own copy, in $(echo "$DIR" | sed "s|^$HOME|~|"))"
  fi

  if [ -n "${MESHPOOL_SRC:-}" ]; then          # a local checkout, for testing this installer
    SRC="$MESHPOOL_SRC"
  else
    if [ -n "$REF" ]; then                     # a branch or tag, for testing: not a release, so no checksum
      step "Downloading meshpool ($REF)..."
      say "  ${DIM}MESHPOOL_REF is set: this is $REF as it is now, not a release, so it is not checked against a checksum.${OFF}"
      curl -fsSL "https://codeload.github.com/$REPO/tar.gz/$REF" -o "$TMP/src.tgz" ||
        die "Could not download meshpool ($REF). Check your internet connection."
    else                                       # the latest release, checked against its SHA256SUMS.txt
      release_source
    fi
    mkdir -p "$TMP/src"
    tar xzf "$TMP/src.tgz" -C "$TMP/src" || die "The download could not be unpacked. Run this again."
    # meshpool-harness/ in a release archive, meshpool-harness-<ref>/ from a branch or tag
    SRC="$(find "$TMP/src" -mindepth 1 -maxdepth 1 -type d -name 'meshpool-harness*' | head -1)"
  fi
  [ -n "$SRC" ] || die "The download was incomplete. Run this again."
  rm -rf "$DIR/app.new" && cp -R "$SRC/app" "$DIR/app.new"
  cp "$SRC/THIRD_PARTY_NOTICES.md" "$DIR/app.new/"
  # The package list this copy is installed from: the in-app update compares it with a new release's list.
  cp "$SRC/packaging/requirements-cli.txt" "$DIR/app.new/requirements-cli.txt"
  # The command runs this file rather than `python -m`: Python then puts the app folder first on sys.path, never the
  # folder the command is typed in, so a project's own json.py or argparse.py is not imported in place of Python's.
  # (`python -P` does the same, but only from Python 3.11, and this installer accepts 3.10.)
  cat > "$DIR/app.new/meshpool_launch.py" <<'PY'
import runpy

runpy.run_module("meshpool_harness", run_name="__main__", alter_sys=True)
PY
  ok "meshpool"

  step "Installing its Python packages..."
  if [ ! -x "$DIR/venv/bin/python" ] || ! "$DIR/venv/bin/python" -c 'import sys' >/dev/null 2>&1; then
    rm -rf "$DIR/venv" && "$PY" -m venv "$DIR/venv" || die "Could not create a Python environment with $PY."
  fi
  "$DIR/venv/bin/python" -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null 2>&1 || true
  "$DIR/venv/bin/python" -m pip install -q --disable-pip-version-check -r "$SRC/packaging/requirements-cli.txt" ||
    { rm -rf "$DIR/app.new"; die "Installing the Python packages failed (see above). Run this again. Your earlier meshpool install, if any, was not changed."; }
  # Only now, with the packages in, does the new app replace the old one: a failed install keeps what worked.
  rm -rf "$DIR/app" && mv "$DIR/app.new" "$DIR/app"
  ok "Packages"

  mkdir -p "$BIN"
  SHIM="#!/bin/sh
PYTHONPATH=\"$DIR/app\" exec \"$DIR/venv/bin/python\" \"$DIR/app/meshpool_launch.py\" \"\$@\""
  printf '%s\n' "$SHIM" > "$BIN/meshpool" && chmod +x "$BIN/meshpool"
  # An earlier install may have put the command in ~/.local/bin: keep that copy current too.
  if [ "$BIN" != "$HOME/.local/bin" ] && [ -f "$HOME/.local/bin/meshpool" ]; then
    printf '%s\n' "$SHIM" > "$HOME/.local/bin/meshpool"
  fi
  if on_path "$BIN"; then NEW_WINDOW=""; else add_to_path; NEW_WINDOW=1; fi
  ok "The meshpool command ($(echo "$BIN" | sed "s|^$HOME|~|")/meshpool)${ADDED:+, added to PATH in $ADDED}"
  say ""

  # Straight into setup: pick how meshpool runs, where it works, and what it may do. Then the session starts.
  if [ -z "${MESHPOOL_NO_SETUP:-}" ] && ! ready && (exec </dev/tty) 2>/dev/null; then
    MESHPOOL_FROM_INSTALLER=1 "$BIN/meshpool" setup </dev/tty || true
    say ""
  fi

  if ready; then
    say "  ${BLUE}meshpool is ready.${OFF} Go to a project folder and type ${BLUE}meshpool${OFF}"
  else
    say "  ${BLUE}meshpool is installed.${OFF} Type ${BLUE}meshpool${OFF} to set it up and start."
    say ""
    say "  ${DIM}No key needed to look around. This prices an example, offline, with no model call:${OFF}"
    "$BIN/meshpool" shadow --sample || true
    say "  ${DIM}Price your own usage: meshpool shadow FILE.jsonl${OFF}"
  fi
  if [ "$(uname -s)" = Linux ]; then
    say "  ${DIM}This terminal install cannot recalculate Excel formulas or render decks. The desktop app can:${OFF}"
    say "  ${DIM}download Meshpool-Linux-x64.tar.gz from https://github.com/$REPO/releases/latest${OFF}"
  fi
  if [ -n "$NEW_WINDOW" ]; then
    say "  ${DIM}Open a new terminal window first, or run this once here:${OFF} export PATH=\"$BIN:\$PATH\""
  fi
  say "  ${DIM}meshpool ui opens the full app in your browser. meshpool setup changes your choices.${OFF}"
  say ""
}

main "$@"
