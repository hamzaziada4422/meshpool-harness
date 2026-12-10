"""The programs Meshpool ships inside its installers, and how the installed app finds them.

Rule: in the packaged app (config.packaged(), or a frozen build) meshpool uses ONLY its own copy of Node.js, uv, Git, Pi,
Chromium, LibreOffice (office_runtime.py), ffmpeg, pandoc and the speech-to-text model. It never falls back to PATH or
a system npx. Codex and OpenCode install on first use with the bundled Node's npx, and OpenHands with the bundled uvx
(harnesses.runner), each at a pinned version. In a source checkout or command-line install nothing changes: PATH and
npx still work.

Layout (packaging/build_all.py), relative to config.APP.parent (macOS: Meshpool.app/Contents/Resources):
  node/            Node.js (bin/node, bin/npx; Windows: node.exe)
  uv/              uv and uvx (Windows: uv.exe, uvx.exe), pinned in packaging/bundled_tools.py: the uvx MCP servers
  git/             Windows: MinGit (cmd, ucrt64, usr/bin).  macOS: bin/git and libexec/git-core
  python/          Python (bin/python3). Windows: runtime/ (python.exe, pythonw.exe, and python3.exe, the name skills use)
  app/vendor/      hermes, pi (with its node_modules), libreoffice, browsers, ffmpeg, pandoc, whisper (the speech model)
"""
from __future__ import annotations

import json
import os
import platform
import sys
import threading
from pathlib import Path

from meshpool_harness import config as C


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


def packaged() -> bool:
    return bool(getattr(sys, "frozen", False)) or C.packaged()


def root() -> Path:
    return C.APP.parent


def node_dir() -> Path:
    return root() / "node"


def bundled_node() -> str | None:
    for p in (node_dir() / "node.exe", node_dir() / "bin" / "node"):
        if p.is_file():
            return str(p)
    return None


def node_exe() -> str | None:
    """Node: the bundled one; in a source checkout also MH_NODE or PATH. None in the packaged app when it is missing."""
    hit = bundled_node()
    if hit or packaged():
        return hit
    import shutil
    return os.environ.get("MH_NODE") or shutil.which("node")


def uv_dir() -> Path:
    return root() / "uv"


def bundled_uv() -> str | None:
    """The uv the app ships (uv/uv, Windows uv/uv.exe), or None. uvx sits beside it."""
    for p in (uv_dir() / "uv.exe", uv_dir() / "uv"):
        if p.is_file():
            return str(p)
    return None


def bundled_npx() -> str | None:
    """npx of the bundled Node (Windows node/npx.cmd, else node/bin/npx), or None."""
    for p in (node_dir() / "npx.cmd", node_dir() / "bin" / "npx"):
        if p.is_file():
            return str(p)
    return None


def bundled_uvx() -> str | None:
    """uvx beside the bundled uv (Windows uv/uvx.exe), or None."""
    for p in (uv_dir() / "uvx.exe", uv_dir() / "uvx"):
        if p.is_file():
            return str(p)
    return None


# MinGit's own programs folder is named after its toolchain: ucrt64 since Git for Windows moved to UCRT (2.56.1, the
# pinned release, has ucrt64/ and no mingw64/), mingw64 before that, clangarm64 on Arm. All are listed, so moving the
# MinGit pin cannot drop it from PATH again; only the ones that exist are used.
MINGIT_PROGRAM_DIRS = ("ucrt64", "mingw64", "clangarm64")


def git_dirs() -> list[Path]:
    """Folders of the bundled Git that belong on PATH (Windows MinGit has three: cmd, its programs folder, usr/bin),
    existing ones only."""
    g = root() / "git"
    if os.name == "nt":
        cands = [g / "cmd", *(g / d / "bin" for d in MINGIT_PROGRAM_DIRS), g / "usr" / "bin"]
    else:
        cands = [g / "bin"]
    return [p for p in cands if p.is_dir()]


def bundled_git() -> str | None:
    for d in git_dirs():
        for n in ("git.exe", "git"):
            if (d / n).is_file():
                return str(d / n)
    return None


def git_exe() -> str | None:
    """The Git every part of the app runs, one that will not pop up the macOS 'install developer tools' dialog. In
    the app: the Git that ships inside it (Contents/Resources/git/bin/git, MinGit on Windows), never a Homebrew or
    Xcode one the customer has. From source: Homebrew's, else PATH's (Apple's /usr/bin/git shim only when the
    developer tools are installed). None when there is no usable Git."""
    import shutil
    if packaged():
        return bundled_git()
    if os.name == "nt":
        return shutil.which("git")
    for c in ("/opt/homebrew/bin/git", "/usr/local/bin/git"):
        if os.path.exists(c):
            return c
    g = shutil.which("git")
    if not g:
        return None
    if sys.platform == "darwin" and g == "/usr/bin/git" and not _xcode_tools():
        return None
    return g


_XCODE: list = []


def _xcode_tools() -> bool:
    """macOS: the command line developer tools are installed (asked once per run: /usr/bin/git is only a shim)."""
    if not _XCODE:
        import subprocess
        try:
            r = subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=10)
            _XCODE.append(r.returncode == 0)
        except (OSError, subprocess.SubprocessError):
            _XCODE.append(False)
    return _XCODE[0]


def bundled_bash() -> str | None:
    """Windows: the bash inside MinGit (git/usr/bin/bash.exe, which the build copies from MinGit's sh.exe; git/bin/
    bash.exe in a full Git; else sh.exe itself, the same bash running in POSIX mode)."""
    g = root() / "git"
    for p in (g / "usr" / "bin" / "bash.exe", g / "bin" / "bash.exe", g / "usr" / "bin" / "sh.exe"):
        if p.is_file():
            return str(p)
    return None


def front_dirs() -> list:
    """The bundled programs' folders that go first on PATH, in order: Node, uv, Git, LibreOffice, ffmpeg, pandoc. [] outside
    the packaged app."""
    if not packaged():
        return []
    front = [str(p) for p in git_dirs()]
    if node_dir().is_dir():
        front.insert(0, str(node_dir() if os.name == "nt" else node_dir() / "bin"))
    if bundled_uv():                                  # `uvx pkg==1.2.3` in mcp.json runs the app's own uv
        front.insert(1 if node_dir().is_dir() else 0, str(uv_dir()))
    lo = vendor_dir("libreoffice") / ("LibreOffice.app/Contents/MacOS" if sys.platform == "darwin" else "program")
    if lo.is_dir():                                   # so skills and agents that look for `soffice` find ours...
        office = C.office_launcher_dir()              # ...through soffice_cli.py: a fresh profile for every command,
        if office:                                    # the clean environment, as Hermes Agent runs it
            front.append(office)
        elif sys.platform == "darwin":                # no launcher: LibreOffice's own folder, which on a Mac holds no
            front.append(str(lo))                     # python (on Windows and Linux it does, so it stays off PATH)
    for name, exe in (("ffmpeg", bundled_ffmpeg()), ("pandoc", bundled_pandoc())):
        if exe and not (name == "ffmpeg" and ffmpeg_needs_newer_macos()):
            front.append(str(Path(exe).parent))       # `ffmpeg` and `pandoc` by name run Meshpool's own copies
    return front


def keep_bytecode_out_of_the_app() -> None:
    """Every helper the app starts on its own Python (MCP servers, engines, Hermes) inherits this process's
    environment: in the packaged app it never writes bytecode, because the app's folder is signed and one new .pyc in
    it breaks the signature (audit 0.0.21, B1). The launchers set PYTHONDONTWRITEBYTECODE=1 already; this covers a
    start that skipped them. A PYTHONPYCACHEPREFIX set on purpose (a user cache folder) is kept."""
    if not packaged():
        return
    if not os.environ.get("PYTHONPYCACHEPREFIX"):
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        sys.dont_write_bytecode = True


def keep_libreoffice_off_screen() -> None:
    """Every program the packaged app starts (agents' shells, skills, kits) inherits SAL_USE_VCLPLUGIN=svp: a
    LibreOffice one of them starts without --headless, or by its full path past meshpool's launcher, still draws
    without the Mac's window system. 17 of the crashes in a 0.0.30 user's crash reports were such runs, on
    LibreOffice's macOS GUI plugin, with a LibreOffice icon in the Dock. Only LibreOffice reads the variable."""
    if packaged():
        os.environ.setdefault("SAL_USE_VCLPLUGIN", "svp")


_LO_GATE_STARTED = False


def _clear_lo_quarantine_soon() -> None:
    """The bundled LibreOffice is on PATH (front_dirs), so the agent's shell may run `soffice` before meshpool ever
    converts a file: take a download's quarantine flag off it now, in the background (lo_run.mac_gate)."""
    global _LO_GATE_STARTED
    if _LO_GATE_STARTED:
        return
    _LO_GATE_STARTED = True

    def run():
        try:
            from meshpool_harness import office_runtime
            office_runtime.find_soffice()
        except Exception as _e:  # noqa: BLE001 - never in the way of starting the app
            swallowed(_e, "bundled._clear_lo_quarantine_soon.run")
    import threading
    threading.Thread(target=run, daemon=True, name="meshpool-lo-gate").start()


def use_bundled_tools() -> None:
    """Put the bundled Node and Git first on this process's PATH, so every child (the agents' shell, the Node agents,
    `git` called by name anywhere in Meshpool, MCP servers started with npx) gets Meshpool's own. Idempotent. Only in
    the packaged app; a source checkout keeps the developer's PATH."""
    if not packaged():
        return
    front = front_dirs()
    cur = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and p not in front]
    os.environ["PATH"] = os.pathsep.join(front + cur)
    if sys.platform == "darwin":
        _clear_lo_quarantine_soon()
    # The agents' shell finds Meshpool's own Python through config.python_shim_dir (never the app's python/bin
    # first: config.user_path); these name the rest. The speech model is a folder
    # faster-whisper loads directly (the skill's transcribe.py also tells the model hub client never to go online; that is
    # not set here, because the agent's shell is also the customer's own and their Hugging Face work must keep working).
    if browsers_dir().is_dir():
        # Every launch (browser use, page checks, a Playwright script the agent runs, the terminal command) finds the
        # Chromium inside the app and never downloads a second copy to ~/Library/Caches/ms-playwright (audit 0.0.23,
        # N4). Set, not defaulted: a value from the user's shell would send Playwright to its own cache again.
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_dir())
        os.environ["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
    model = whisper_model_dir()
    if model:
        os.environ.setdefault("MESHPOOL_WHISPER_MODEL", str(model))
    if sys.executable:
        os.environ.setdefault("MESHPOOL_PYTHON", sys.executable)
        if bundled_uv():                              # uvx uses the app's Python 3.12, never a downloaded one
            os.environ.setdefault("UV_PYTHON", sys.executable)
            os.environ.setdefault("UV_PYTHON_DOWNLOADS", "never")


def bundled_program(name: str) -> str | None:
    """<app>/vendor/<name>/<name>(.exe) when this build has it (ffmpeg, pandoc), else None."""
    for n in (f"{name}.exe", name):
        p = vendor_dir(name) / n
        if p.is_file():
            return str(p)
    return None


def bundled_ffmpeg() -> str | None:
    return bundled_program("ffmpeg")


def bundled_pandoc() -> str | None:
    return bundled_program("pandoc")


def whisper_model_dir() -> Path | None:
    """The speech-to-text model that ships in the app (a CTranslate2 folder faster-whisper loads offline), or None."""
    d = vendor_dir("whisper")
    for p in sorted(d.glob("*")) if d.is_dir() else ():
        if (p / "model.bin").is_file() and (p / "config.json").is_file():
            return p
    return None


CHROMIUM_NEEDS_MACOS = (13, 0)          # Playwright's Chromium 159 (the one in the app); packaging/mac/check_minos.py exempts it at 13


def browser_needs_newer_macos() -> str:
    """The app opens on macOS 11, but its Chromium needs macOS 13: on a Mac in between, why browser use cannot run
    ("" everywhere else). Web search and page reading do not need a browser."""
    if sys.platform != "darwin" or not packaged():
        return ""
    try:
        v = tuple(int(x) for x in platform.mac_ver()[0].split(".")[:2])
    except ValueError:
        return ""
    if len(v) < 2 or v >= CHROMIUM_NEEDS_MACOS:
        return ""
    return (f"Browser use needs macOS {CHROMIUM_NEEDS_MACOS[0]} or later; this Mac runs macOS {v[0]}.{v[1]}. "
            "web_search, web_research and fetch_url read public pages without a browser.")


def browsers_dir() -> Path:
    """Playwright's Chromium, installed into the app at build time (app/vendor/browsers)."""
    return C.APP / "vendor" / "browsers"


def vendor_dir(name: str) -> Path:
    return C.APP / "vendor" / name


FFMPEG_ARM64_NEEDS_MACOS = (12, 0)      # the Apple silicon ffmpeg in the app (read from the file); packaging/mac/verified_minos.json


def ffmpeg_needs_newer_macos() -> str:
    """The app opens on macOS 11, but the Apple silicon ffmpeg needs macOS 12: on such a Mac, why audio and video
    conversion is not offered ("" everywhere else, including every Intel Mac). Speech to text does not use ffmpeg."""
    if sys.platform != "darwin" or not packaged() or platform.machine() != "arm64":
        return ""
    try:
        v = tuple(int(x) for x in platform.mac_ver()[0].split(".")[:2])
    except ValueError:
        return ""
    if len(v) < 2 or v >= FFMPEG_ARM64_NEEDS_MACOS:
        return ""
    return (f"Audio and video conversion needs macOS {FFMPEG_ARM64_NEEDS_MACOS[0]} or later on Apple silicon; this Mac runs "
            f"macOS {v[0]}.{v[1]}. Speech to text, PDF, image, document and spreadsheet tools are not affected.")


_VERSIONS: dict[tuple, str] = {}
_VLOCK = threading.Lock()


def program_version(exe: str, arg: str = "--version") -> str:
    """First line of `exe arg`, e.g. "pandoc 2.19.2" ("" if it does not run). Asked once per program and cached; a
    probe that hangs or fails must never break the settings page, so it is short and never raises."""
    key = (exe, arg)
    with _VLOCK:                                  # the start-up warm-up and the first request never both run it
        return _program_version(exe, arg, key)


def _disk_key(exe: str, arg: str) -> str | None:
    try:
        st = os.stat(exe)
        return f"{exe}|{arg}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        return None


def _disk_cache():
    return C.runs_dir() / "tool-versions.json"


def _program_version(exe: str, arg: str, key: tuple) -> str:
    """A program's version is read once per install, not once per launch: starting ffmpeg and pandoc just to read a
    version number cost two process starts and hundreds of file opens at every launch (each one scanned by antivirus
    on a business laptop). The answer is kept on disk against the program's size and date, so a new file is asked again."""
    if key not in _VERSIONS:
        import subprocess
        dk, saved = _disk_key(exe, arg), {}
        try:
            saved = json.loads(_disk_cache().read_text()) if dk else {}
        except (OSError, ValueError):
            saved = {}
        if dk and isinstance(saved.get(dk), str) and saved[dk]:
            _VERSIONS[key] = saved[dk]
            return _VERSIONS[key]
        try:
            r = subprocess.run([exe, arg], capture_output=True, text=True, timeout=8, errors="replace",
                               stdin=subprocess.DEVNULL)
            lines = (r.stdout or r.stderr).strip().splitlines()
            _VERSIONS[key] = (lines[0].strip() if r.returncode == 0 and lines else "")[:120]
        except (OSError, subprocess.SubprocessError, ValueError):
            _VERSIONS[key] = ""
        if dk and _VERSIONS[key]:
            try:
                saved = {k: v for k, v in saved.items() if isinstance(v, str)}
                saved[dk] = _VERSIONS[key]
                _disk_cache().parent.mkdir(parents=True, exist_ok=True)
                part = _disk_cache().with_suffix(f".{os.getpid()}.tmp")
                part.write_text(json.dumps(saved))
                os.replace(part, _disk_cache())
            except OSError:
                pass
    return _VERSIONS[key]


def speech_status() -> dict:
    """{"ok", "detail", "fix"} for speech to text: the faster-whisper package and the model in the app."""
    import importlib.util
    model = whisper_model_dir()
    try:
        pkg = importlib.util.find_spec("faster_whisper") is not None
    except (ImportError, ValueError):
        pkg = False
    if pkg and model:
        ver = ""
        try:
            from importlib import metadata
            ver = f"faster-whisper {metadata.version('faster-whisper')}, CTranslate2 {metadata.version('ctranslate2')}, "
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "bundled.speech_status")
        return {"ok": True, "detail": f"{ver}model {model.name} ({model}), works offline", "fix": ""}
    if packaged():
        return {"ok": False, "detail": "missing from this install", "fix": "Missing from this install; reinstall meshpool."}
    what = "the faster-whisper package" if not pkg else "the speech model"
    if pkg:                # the package is installed: only the model weights are missing, so do not say to install it again
        return {"ok": False, "detail": "the speech model is not here",
                "fix": "faster-whisper is installed. Set MESHPOOL_WHISPER_MODEL to a faster-whisper model folder "
                       "(Systran/faster-whisper-base), or use the desktop app, which includes the model."}
    return {"ok": False, "detail": f"{what} is not here",
            "fix": "The desktop app includes speech to text. In a terminal install: pip install faster-whisper, then set "
                   "MESHPOOL_WHISPER_MODEL to a faster-whisper model folder (Systran/faster-whisper-base)."}
