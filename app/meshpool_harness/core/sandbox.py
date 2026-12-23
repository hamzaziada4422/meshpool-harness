"""Sandbox for the agent's shell commands (G-01, G-02, OSS-17).

On by default where the computer has the tool, except in Full access (MH_SANDBOX=1 forces it on, MH_SANDBOX=0 off).
Commands can read everything but write only inside the project folder, the temporary folders and the usual tool caches
(pip, npm, cargo), so a mistaken or hostile command - including a shell redirection - cannot damage the rest of the
computer. MH_SANDBOX_NETWORK=0 (Settings, or `meshpool --no-network`) also cuts the network.
Linux uses bubblewrap (bwrap --ro-bind / / plus writable binds, --unshare-net): the system's when it can start here,
else the copy the Linux app carries (vendor/bwrap, built by packaging/linux/build_bwrap.sh). bubblewrap needs
unprivileged user namespaces; where the kernel refuses them (or, on Ubuntu 23.10 and later, AppArmor refuses them to a
copy without a profile) neither starts, and commands run without it, as on Windows. macOS uses sandbox-exec with a
Seatbelt profile in the same shape Codex's (openai/codex, Apache-2.0) uses: allow default, deny file-write*, then allow
the listed folders; see THIRD_PARTY_NOTICES.md. Windows has neither, and says so once.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from meshpool_harness import fsnames


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_SAID: set = set()
_ON = ("1", "on", "true", "yes")
_OFF = ("0", "off", "false", "no")


def _setting(name: str) -> str:
    v = os.environ.get(name, "").strip().lower()
    if not v:
        try:
            from meshpool_harness import config as C
            v = str(C.read().get(name, "")).strip().lower()
        except Exception:  # noqa: BLE001
            v = ""
    return v


def requested(mode: str | None = None) -> bool:
    """Should this command be sandboxed if the computer can? Explicit setting wins; otherwise on unless Full access
    or Skip permissions (both reach the network and paths outside the folder without asking)."""
    v = _setting("MH_SANDBOX")
    if v in _ON:
        return True
    if v in _OFF:
        return False
    return mode not in ("auto", "skip", "bypass")


def enabled() -> bool:
    return requested(None)


def network_allowed() -> bool:
    return _setting("MH_SANDBOX_NETWORK") not in _OFF


_STARTS: dict = {}                   # bubblewrap program -> (it starts a sandbox here, what it said when it did not)


def _bundled_bwrap() -> str | None:
    """The bubblewrap the Linux app carries (<app>/vendor/bwrap/bwrap), when this build has it."""
    try:
        from meshpool_harness import bundled
        return bundled.bundled_program("bwrap")
    except Exception:  # noqa: BLE001
        return None


def bwrap_starts(path: str) -> tuple[bool, str]:
    """(bubblewrap at `path` can make its sandbox on this computer, its error when it cannot). Asked once per program:
    it needs unprivileged user namespaces, which some kernels turn off, and which Ubuntu 23.10 and later allow only to
    programs with an AppArmor profile (the distribution's /usr/bin/bwrap has one, a copy elsewhere does not)."""
    hit = _STARTS.get(path)
    if hit is None:
        try:
            r = subprocess.run([path, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid",
                                "--unshare-net", "--die-with-parent", "--", "true"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=15,
                               stdin=subprocess.DEVNULL)
            hit = (r.returncode == 0, " ".join((r.stderr or "").split())[:300])
        except (OSError, subprocess.SubprocessError) as e:
            hit = (False, str(e)[:300])
        _STARTS[path] = hit
    return hit


def bwrap_program(which=None) -> str:
    """The bubblewrap commands run in: "bwrap" (the system's, on PATH) or the full path of the app's own copy,
    whichever starts a sandbox here, the system's first (on Ubuntu its AppArmor profile lets it start where a copy
    cannot); "" when none can. A `which` given by the caller (tests) is taken at its word, without starting it."""
    real = which is None
    system = (which or shutil.which)("bwrap")
    cands = [("bwrap", system)] if system else []
    own = _bundled_bwrap() if real else None
    if own and not (system and os.path.realpath(own) == os.path.realpath(system)):
        cands.append((own, own))
    for name, path in cands:
        if not real or bwrap_starts(path)[0]:
            return name
    return ""


def available(platform: str | None = None, which=None) -> bool:
    plat = platform or sys.platform
    return (plat.startswith("linux") and bool(bwrap_program(which))) or \
        (plat == "darwin" and bool((which or shutil.which)("sandbox-exec")))


def _say(key: str, msg: str) -> None:
    if key not in _SAID:
        _SAID.add(key)
        print(f"[meshpool] {msg}", file=sys.stderr)


def install_command(os_release: str | None = None) -> str:
    """The command that installs bubblewrap on this Linux, from /etc/os-release (ID and ID_LIKE); "" when unknown."""
    if os_release is None:
        try:
            os_release = Path("/etc/os-release").read_text(encoding="utf-8", errors="replace")
        except OSError:
            os_release = ""
    ids = []
    for line in os_release.splitlines():
        k, _, v = line.partition("=")
        if k.strip() in ("ID", "ID_LIKE"):
            ids += v.strip().strip('"').lower().split()
    for keys, cmd in ((("debian", "ubuntu", "linuxmint", "pop", "elementary", "raspbian"), "sudo apt install bubblewrap"),
                      (("fedora", "rhel", "centos", "rocky", "almalinux"), "sudo dnf install bubblewrap"),
                      (("arch", "manjaro", "endeavouros"), "sudo pacman -S bubblewrap"),
                      (("opensuse", "suse", "opensuse-leap", "opensuse-tumbleweed"), "sudo zypper install bubblewrap"),
                      (("alpine",), "sudo apk add bubblewrap"), (("void",), "sudo xbps-install bubblewrap"),
                      (("gentoo",), "sudo emerge sys-apps/bubblewrap"), (("nixos",), "add bubblewrap to your system packages")):
        if any(i in keys for i in ids):
            return cmd
    return ""


_ASKS = ("meshpool asks once before it runs ordinary commands in your folder without it, then only before risky steps, "
         "such as deleting files, using the internet or installing something. Undo covers the changes.")


def unavailable_notice(platform: str | None = None, which=None, os_release: str | None = None) -> str:
    """Why commands run without the sandbox, in plain words, with the one command that fixes it where there is one."""
    plat = platform or sys.platform
    if plat.startswith("win"):
        return "The command sandbox is not available on Windows. " + _ASKS
    if plat == "darwin":
        return "The command sandbox needs sandbox-exec, which this Mac does not have, so commands run without it."
    cmd = install_command(os_release)
    system = (which or shutil.which)("bwrap")
    if system or _bundled_bwrap():
        why = ("The command sandbox (bubblewrap) cannot start on this computer: the system does not let programs make "
               "the user namespaces it needs. ")
        # Ubuntu 23.10 and later allow them only to programs with an AppArmor profile; the distribution's package has
        # one, so installing it helps there. Where the kernel turns them off for everyone, nothing short of a system
        # setting does, and that is not asked of anyone.
        fix = f" To turn the sandbox on, run: {cmd}" if cmd and not system else ""
    else:
        why = "The command sandbox needs bubblewrap, which this computer does not have. "
        fix = f" To turn the sandbox on, run: {cmd}" if cmd else ""
    return why + _ASKS + fix


PLAIN_NOTICE = "meshpool will ask before it changes or runs anything on your computer."


def unavailable_parts(platform: str | None = None, which=None, os_release: str | None = None) -> tuple:
    """(what the chat shows, the technical detail behind a "Details" toggle): the plain sentence a non-technical person
    reads, and the full notice (why, and the install command where there is one) for support."""
    return PLAIN_NOTICE, unavailable_notice(platform, which, os_release)


_GIT_DIRS: dict = {}                 # root -> (what the answer depends on, the answer): one git process per folder


def _git_dirs_key(root: Path):
    """What _git_dirs(root) depends on: the nearest .git above root (its identity, and its time and size when it is a
    worktree's "gitdir:" file) and the GIT_* variables that move it. Stat calls only, no process."""
    env = tuple((k, os.environ.get(k, "")) for k in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_CEILING_DIRECTORIES",
                                                     "GIT_DISCOVERY_ACROSS_FILESYSTEM"))
    for d in (root, *root.parents):
        p = d / ".git"
        try:
            st = os.lstat(p)
        except OSError:
            continue
        isdir = os.path.isdir(p)
        return env, str(p), st.st_ino, st.st_mode, None if isdir else (st.st_mtime_ns, st.st_size)
    return env, None


def _git_dirs(root: Path) -> list[str]:
    """The repository folders git writes to for a command run in ``root``: its own git dir and the shared one. They
    lie outside ``root`` for a project in a subfolder of a repository (``<repo>/.git``) and for a worktree copy
    (``<main>/.git`` and ``<main>/.git/worktrees/<name>``), so without them every commit, stash or add failed there.
    Kept per folder while its nearest .git is the same: every sandboxed command ran git rev-parse before."""
    root = Path(root)
    key = _git_dirs_key(root)
    hit = _GIT_DIRS.get(str(root))
    if hit is not None and hit[0] == key:
        return list(hit[1])
    out = _git_dirs_run(root)
    if out is None:                              # git missing or too slow this time: ask again next command
        return []
    if len(_GIT_DIRS) > 256:
        _GIT_DIRS.clear()
    _GIT_DIRS[str(root)] = (key, tuple(out))
    return out


def _git_dirs_run(root: Path) -> list[str] | None:
    import subprocess
    from meshpool_harness import bundled
    try:
        r = subprocess.run([bundled.git_exe() or "git", "-C", str(root), "rev-parse", "--git-common-dir", "--git-dir"],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return []                                  # not inside a repository (or no git)
    out = []
    for line in r.stdout.splitlines():
        line = line.strip()
        if line:
            p = Path(line)
            out.append(str((p if p.is_absolute() else Path(root) / p).resolve()))
    return out


def _in_place(path: str, elsewhere: bool = True) -> bool:
    """A cache folder in the home folder is where its name says, or in another folder of ~/.cache or ~/Library/Caches.
    `rm -rf ~/.npm; ln -s ~ ~/.npm` in one command opened the whole home folder to the next one: a sandbox follows the
    link it is given. elsewhere: a cache linked to a folder outside home (a bigger disk) counts too. Not on a Mac, where
    a command could make such a link itself: that cache is read-only there (MH_SANDBOX_WRITE names one to open)."""
    home, there = fsnames.realpath(Path.home()), fsnames.realpath(path)
    typed = os.path.abspath(path)
    for h in (os.path.abspath(str(Path.home())), home):
        if _under(typed, h):
            typed = os.path.join(home, os.path.relpath(typed, h))
            if elsewhere and not _under(there, home) and not _under(home, there):
                return True
            return there == typed or any(there != c and _under(there, c) for c in (
                os.path.join(home, ".cache"), os.path.join(home, "Library", "Caches")))
    return True


def linked_caches() -> list[str]:
    """The usual cache folders that are links a Mac's sandbox keeps read-only, as "~/.npm"."""
    return [f"~/{n}" for n in (".cache", ".npm", ".cargo", ".local", ".pnpm-store")
            if os.path.isdir(Path.home() / n) and not _in_place(str(Path.home() / n), elsewhere=False)]


def _writable(root: Path, offline: bool = False) -> list[str]:
    home = Path.home()
    if offline:
        # a command that ran without a question (review, 0.0.18): no ~/.local/bin, ~/.cargo/env or pip config to
        # plant code in that later runs outside the sandbox. Package folders are for installs, and those ask.
        cands = [str(root), "/tmp", "/var/tmp", str(home / ".cache")]
    else:
        cands = [str(root), "/tmp", "/var/tmp", str(home / ".cache"), str(home / ".npm"), str(home / ".cargo"),
                 str(home / ".local"), str(home / ".meshpool"), str(home / ".config" / "pip"),
                 str(home / ".pnpm-store")]
    cands = cands[:1] + [c for c in cands[1:] if _in_place(c)]
    cands += _git_dirs(root)
    try:                    # where Python keeps bytecode for the agent's shell (macOS: ~/Library/Caches, not ~/.cache)
        from meshpool_harness import config as C
        if C.packaged() and _in_place(str(C.pycache_dir())):
            cands.append(str(C.pycache_dir()))
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.sandbox._writable")
    extra = os.environ.get("MH_SANDBOX_WRITE", "")
    cands += [x for x in extra.split(os.pathsep) if x]
    return [c for c in dict.fromkeys(cands) if os.path.isdir(c)]


def _data_folder() -> str | None:
    """meshpool's data folder (config.home()), resolved, when it exists."""
    try:
        from meshpool_harness import config as C
        p = Path(C.home()).resolve()
        return str(p) if p.is_dir() else None
    except Exception:  # noqa: BLE001
        return None


def _under(p: str, base: str) -> bool:
    """p is base or inside it (Windows paths are not case sensitive: C:\\Users and c:\\users are one folder)."""
    p, base = os.path.normcase(p), os.path.normcase(base)
    return p == base or p.startswith(base.rstrip(os.sep) + os.sep)


_SECRET_DIRS = (".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure", ".password-store", ".config/gh",
                ".config/gcloud", ".config/hub", ".config/op", ".terraform.d")
_SECRET_FILES = (".netrc", ".git-credentials", ".npmrc", ".pypirc", ".pgpass", ".my.cnf", ".config/git/credentials")
_DATA_SECRETS = ("meshpool.config", "mcp.json", "mcp-auth.json", "connectors.json", "harnesses")


def _hidden(root: Path) -> tuple[list[str], list[str]]:
    """(folders, files) a command that ran without a question may not read (review, 0.0.18): keys and tokens in the
    home folder and meshpool's own settings (the API key), unless the chat works inside one of them."""
    home = Path.home()
    dirs = [home / d for d in _SECRET_DIRS]
    files = [home / f for f in _SECRET_FILES]
    data = _data_folder()
    if data:
        for n in _DATA_SECRETS:
            (dirs if n == "harnesses" else files).append(Path(data) / n)
    try:
        from meshpool_harness import config as C
        files.append(Path(C.config_path()))
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.sandbox._hidden")
    r = os.path.realpath(str(root))
    keep = lambda p: not (_under(r, os.path.realpath(str(p))) or _under(os.path.realpath(str(p)), r))  # noqa: E731
    d = [os.path.realpath(str(p)) for p in dirs if p.is_dir() and keep(p)]
    f = [os.path.realpath(str(p)) for p in files if p.is_file() and keep(p)]
    return list(dict.fromkeys(d)), list(dict.fromkeys(f))


def _locked(root: Path) -> list[str]:
    """Files a command that ran without a question may not change, though they sit in a writable folder: git's hooks
    and config (they run programs at the next commit, outside the sandbox) and the project's .meshpool rules."""
    out = []
    for g in dict.fromkeys(_git_dirs(root) + [str(Path(root) / ".git")]):
        for n in ("hooks", "config"):
            p = Path(g) / n
            if p.exists():
                out.append(os.path.realpath(str(p)))
    m = Path(root) / ".meshpool"
    if m.exists():
        out.append(os.path.realpath(str(m)))
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- LibreOffice commands outside the sandbox
_OFFICE_PROGS = {"soffice", "libreoffice", "soffice.exe", "soffice.bin", "soffice.com", "soffice.cmd",
                 "libreoffice.cmd"}
_OFFICE_FLAGS = {"--headless", "--invisible", "--norestore", "--nolockcheck", "--nologo", "--nodefault",
                 "--nofirststartwizard", "--calc", "--writer", "--impress", "--draw", "--math", "--web", "--global",
                 "--cat"}
_OFFICE_VALUE = {"--convert-to", "--outdir", "--infilter"}
_SHELL_META = re.compile(r"[|<>`]|\$[({]|(?<!&)&(?!&)")


def _office_args(args: list[str], cwd: str) -> tuple[list[str], str] | None:
    """(input files, output folder) of one soffice command that converts or prints to the console, or None when it
    does anything else (opens a window, runs a macro, prints, takes a profile of its own, a flag not known here)."""
    files, outdir, convert = [], cwd, False
    it = iter(args)
    for a in it:
        if a.startswith("-"):                            # LibreOffice takes -flag and --flag alike
            key = "--" + a.lstrip("-").split("=", 1)[0]
            val = a.split("=", 1)[1] if "=" in a else None
            if key in _OFFICE_FLAGS and val is None:
                convert = convert or key == "--cat"
                continue
            if key in _OFFICE_VALUE:
                if val is None:
                    val = next(it, None)
                if not val:
                    return None
                if key == "--convert-to":
                    convert = True
                elif key == "--outdir":
                    outdir = os.path.join(cwd, os.path.expanduser(val))
                continue
            return None                                  # -env:..., --print-to-file, --accept=, macro options ...
        if "://" in a or a.lower().startswith(("macro:", "vnd.sun.star", "slot:", "service:", ".uno:")):
            return None
        files.append(os.path.join(cwd, os.path.expanduser(a)))
    return (files, outdir) if convert and files else None


def office_only(script: str, root, cwd=None) -> bool:
    """True when a shell command does nothing but LibreOffice conversions of files the sandbox would let it read, into
    folders the sandbox would let it write (the project, or the system's temp folders), with `mkdir` and `cd`
    around them. Such a command runs outside the sandbox (core/tools.py): there LibreOffice needs a local socket to
    start, which a command that ran without a question cannot open on a Mac (its network is cut), and that made
    `soffice --convert-to` work or fail depending on whether the step was asked. Hermes Agent never sandboxes it.
    Anything else in the command (a pipe, a redirect, another program, a macro, a path elsewhere) keeps the sandbox."""
    import glob
    import shlex
    import tempfile
    text = str(script or "").strip()
    if not text or _SHELL_META.search(text) or "\\\n" in text:
        return False
    root_r = os.path.realpath(str(root))
    out_ok = [root_r] + [os.path.realpath(p) for p in ("/tmp", "/var/tmp", tempfile.gettempdir()) if os.path.isdir(p)]
    locked = _locked(Path(root))
    hd, hf = _hidden(Path(root))
    secret = [os.path.realpath(str(p)) for p in hd + hf]
    here = os.path.realpath(str(cwd or root))

    home = os.path.realpath(str(Path.home()))

    def writable(p: str) -> bool:
        rp = os.path.realpath(p)
        if _under(rp, home) and not _under(rp, root_r):          # the home folder only where the project is
            return False
        return any(_under(rp, b) for b in out_ok) and not any(_under(rp, b) for b in locked) and \
            not any(_under(rp, s) for s in secret)

    def readable(p: str) -> bool:
        hits = glob.glob(p) if any(c in p for c in "*?[") else [p]
        return bool(hits) and all(not any(_under(os.path.realpath(h), s) for s in secret) for h in hits)

    seen = False
    for part in re.split(r"&&|;|\n", text):
        try:
            words = shlex.split(part, posix=True)
        except ValueError:
            return False
        if not words:
            continue
        prog = os.path.basename(words[0]).lower()
        if prog == "cd" and len(words) == 2:
            here = os.path.realpath(os.path.join(here, os.path.expanduser(words[1])))
            continue
        if prog == "mkdir":
            dirs = [w for w in words[1:] if w not in ("-p", "--parents")]
            if not dirs or any(w.startswith("-") for w in dirs) or \
                    not all(writable(os.path.join(here, os.path.expanduser(d))) for d in dirs):
                return False
            continue
        if prog not in _OFFICE_PROGS:
            return False
        got = _office_args(words[1:], here)
        if got is None:
            return False
        files, outdir = got
        if not writable(outdir) or not all(readable(f) for f in files):
            return False
        seen = True
    return seen


# ---------------------------------------------------------------- the user's own LibreOffice, by its full path
# The `soffice` first on the agent's PATH is meshpool's launcher (soffice_cli.py): meshpool's LibreOffice, which never
# shows in the Dock, with a fresh profile, the clean environment, --headless, and lo_run's crash retry, memory slots,
# timeout and orphan guard. A command that names a LibreOffice by its full path gets past all of that: the user's own
# /Applications/LibreOffice.app showed in their Dock and crashed there (Edita, Dec 2026: the model found it with a
# glob in Python, then ran it by path to recalculate a workbook). Such a call is rewritten to the launcher with the
# same arguments; a script that would start it where the shell cannot rewrite it is refused before it runs.
_LO_NAMES = {"soffice", "soffice.bin", "soffice.exe", "soffice.com", "soffice.bin.exe", "libreoffice",
             "libreoffice.exe", "org.libreoffice.libreoffice"}
# where a LibreOffice lives: a Mac app (the user's, ~/Applications, any LibreOffice*.app), an install's program
# folder (Linux /usr/lib/libreoffice, /opt/libreoffice*, Windows Program Files), a system bin folder, snap or flatpak
_LO_HOME = re.compile(r"\.app/contents/macos/[^/]+$|/program/[^/]+$|^(?:/usr(?:/local)?|/opt/homebrew|/snap|"
                      r"/var/lib/flatpak/exports|.*/\.local/share/flatpak/exports)?/bin/[^/]+$")
# a mention of one, in a script or a string: what the shell cannot rewrite
_LO_MENTION = re.compile(
    r"contents[/\\]+macos[/\\]+(?:soffice|libreoffice)|libreoffice[^/\\\s'\"]*\.app|program[/\\]+soffice(?:\.bin|\.exe|"
    r"\.com)?\b|program files(?: \(x86\))?[/\\]+libreoffice|/(?:usr/lib(?:64)?|opt)/libreoffice|"
    r"/(?:usr(?:/local)?|opt/homebrew|snap)/bin/(?:soffice|libreoffice)|org\.libreoffice\.libreoffice|"
    r"\bopen\b[\s'\",]{1,6}-\w*a[\s'\",]{1,6}libreoffice|application\s+[\"']libreoffice", re.I)
# what runs another program from inside a script (Python, Node, Perl, Ruby, AppleScript)
_RUNS = re.compile(r"\b(?:subprocess|popen|os\.system|os\.exec\w*|os\.spawn\w*|check_output|check_call|child_process|"
                   r"exec(?:file)?sync|spawn(?:sync)?|system|exec|do shell script|tell application|start-process)\b|`",
                   re.I)
# programs that run what follows them; their own options and values are skipped
_WRAPPERS = {"env", "nohup", "exec", "time", "nice", "timeout", "gtimeout", "caffeinate", "arch", "stdbuf", "xargs",
             "command"}
_WRAPPER_VALUE = {"-I", "-n", "-P", "-L", "-s", "-d", "-E", "-u", "-k"}
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish", "eval", "pwsh", "powershell", "cmd", "source", "."}
_INTERP = re.compile(r"(?:python[\d.]*w?|node(?:js)?|perl|ruby|osascript|deno|bun|php|rscript|julia|swift|uv)$")
_DECLARE = {"export", "declare", "local", "readonly", "typeset"}


def office_binary(word: str) -> bool:
    """`word` (a command's program, unquoted) is a LibreOffice by its path, not meshpool's `soffice` launcher: a bare
    `soffice` is the launcher, found on PATH."""
    w = str(word or "").replace("\\", "/").lower()
    if "/" not in w:
        return False
    name = w.rsplit("/", 1)[1]
    if name not in _LO_NAMES and not re.fullmatch(r"libreoffice[\d.]+", name):
        return False
    parent = w.rsplit("/", 1)[0].rstrip("/")
    if parent.endswith("/office-bin"):                   # meshpool's launcher folder (config.office_launcher_dir)
        return False
    return bool(_LO_HOME.search(w)) or w.startswith(("/", "~", "$home", "${home}")) or bool(re.match(r"[a-z]:/", w))


def _paren_end(text: str, i: int) -> int:
    """The index of the `)` that closes a `$(` whose inside starts at i (len(text) when none)."""
    depth, n = 1, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            j = text.find("'", i + 1)
            i = n if j < 0 else j + 1
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    return n


def _word_end(text: str, i: int, end: int, subs: list) -> int:
    """The end of the shell word that starts at i; command substitutions inside it go into subs as (start, end)."""
    while i < end:
        c = text[i]
        if c in " \t\n;&|()<>":
            break
        if c == "\\":
            i += 2
        elif c == "'":
            j = text.find("'", i + 1, end)
            i = end if j < 0 else j + 1
        elif c == '"':
            i += 1
            while i < end and text[i] != '"':
                if text[i] == "\\":
                    i += 2
                elif text.startswith("$(", i):
                    e = _paren_end(text, i + 2)
                    subs.append((i + 2, min(e, end)))
                    i = e + 1
                elif text[i] == "`":
                    e = text.find("`", i + 1, end)
                    e = end if e < 0 else e
                    subs.append((i + 1, e))
                    i = e + 1
                else:
                    i += 1
            i += 1
        elif text.startswith("$(", i):
            e = _paren_end(text, i + 2)
            subs.append((i + 2, min(e, end)))
            i = e + 1
        elif c == "`":
            e = text.find("`", i + 1, end)
            e = end if e < 0 else e
            subs.append((i + 1, e))
            i = e + 1
        else:
            i += 1
    return min(i, end)


def _unquote(w: str) -> str:
    import shlex
    try:
        got = shlex.split(w, posix=True)
    except ValueError:
        return w
    return got[0] if len(got) == 1 else w


def _scan(text: str, start: int = 0, end: int | None = None, out: list | None = None) -> list:
    """The simple commands of a shell script, each {"words": [(start, end, unquoted)], "here": [(start, end)]}: its
    words (redirections left out) and the bodies of its heredocs. Comments are skipped; the commands inside $(...)
    and backticks are commands of their own. Enough of bash for finding which program each command runs."""
    end = len(text) if end is None else end
    out = [] if out is None else out
    cur = {"words": [], "here": []}
    out.append(cur)
    pending: list = []                                   # heredocs whose bodies start at the next newline
    i = start
    while i < end:
        c = text[i]
        if c in " \t":
            i += 1
            continue
        if c == "\\" and text[i + 1:i + 2] == "\n":
            i += 2
            continue
        if c in "\n;&|()":
            if c == "\n" and pending:
                i += 1
                for delim, strip, owner in pending:      # each body, up to its delimiter line
                    bs = i
                    while i < end:
                        nl = text.find("\n", i, end)
                        line_end = end if nl < 0 else nl
                        line = text[i:line_end]
                        if (line.lstrip("\t") if strip else line) == delim:
                            owner["here"].append((bs, i))
                            i = line_end + 1
                            break
                        i = line_end + 1
                    else:
                        owner["here"].append((bs, end))
                pending = []
            else:
                i += 2 if text[i:i + 2] in ("&&", "||", ";;", "|&") else 1
            if cur["words"] or cur["here"]:
                cur = {"words": [], "here": []}
                out.append(cur)
            continue
        if c == "#":                                     # a comment, to the end of the line
            nl = text.find("\n", i, end)
            i = end if nl < 0 else nl
            continue
        m = re.match(r"\d*(<<<|<<-|<<|>>|>&|<&|&>|>\||<>|<|>)", text[i:end])
        if m:
            i += m.end()
            while i < end and text[i] in " \t":
                i += 1
            ws = i
            i = _word_end(text, i, end, [])
            if m.group(1) in ("<<", "<<-") and i > ws:
                pending.append((_unquote(text[ws:i]), m.group(1) == "<<-", cur))
            continue
        subs: list = []
        ws = i
        i = _word_end(text, i, end, subs)
        if i == ws:
            i += 1
            continue
        cur["words"].append((ws, i, _unquote(text[ws:i])))
        for a, b in subs:
            _scan(text, a, b, out)
    return out


def _program(words: list) -> int:
    """The index of the word a simple command runs past its variable assignments and wrappers (`env`, `nohup`,
    `timeout 60`, `xargs -I{}`), or len(words) when it runs none."""
    k = 0
    while k < len(words):
        w = words[k][2]
        if re.match(r"[A-Za-z_]\w*=", w):
            k += 1
            continue
        name = os.path.basename(w.replace("\\", "/")).lower()
        if name in _WRAPPERS and not (name == "command" and k + 1 < len(words) and words[k + 1][2] in ("-v", "-V")):
            k += 1
            while k < len(words):
                w = words[k][2]
                if w in _WRAPPER_VALUE:                  # an option and its value: xargs -I {}, nice -n 5
                    k += 2
                elif w.startswith("-") or re.match(r"[A-Za-z_]\w*=|[\d.]+[smhd]?$", w):
                    k += 1                               # other options, VAR=value, timeout's duration
                else:
                    break
            continue
        return k
    return len(words)


def _launcher_word(word: str, launcher: str | None, powershell: bool) -> str:
    """What runs meshpool's launcher in place of the LibreOffice `word`: the launcher by its full path when there is one,
    so a LibreOffice further on PATH is never found instead, else plain `soffice`."""
    name = "libreoffice" if os.path.basename(word.replace("\\", "/")).lower().startswith("libreoffice") else "soffice"
    if not launcher:
        return name
    import shlex
    if powershell:
        return "'" + str(Path(launcher) / f"{name}.cmd").replace("'", "''") + "'"
    return shlex.quote(str(Path(launcher) / name).replace("\\", "/"))


def _default_launcher() -> str | None:
    try:
        from meshpool_harness import config as C
        return C.office_launcher_dir() or None
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.sandbox._default_launcher")
        return None


def _lo_app(word: str) -> bool:
    w = os.path.basename(str(word).replace("\\", "/").rstrip("/")).lower()
    return w in ("libreoffice", "libreoffice.app") or w.startswith("org.libreoffice")


def system_office_rewrite(command: str, launcher: str | None = "", powershell: bool = False) -> tuple[str, list]:
    """(command, the LibreOffice paths it named): each plain call to a LibreOffice by its path (`/Applications/
    LibreOffice.app/Contents/MacOS/soffice ...`, /usr/bin/soffice, Program Files, snap, flatpak, `open -a
    LibreOffice`, a variable set to one) runs meshpool's `soffice` launcher instead, with the same arguments. The
    launcher adds --headless and a profile of its own. Text that only names LibreOffice (echo, grep, comments, file
    names, heredocs) is left as it is. launcher: the launcher's folder ("" finds it, None means plain `soffice`)."""
    try:
        return _office_rewrite(command, launcher, powershell)
    except Exception as _e:  # noqa: BLE001 - a bug here must never stop the user's command; it runs as typed
        swallowed(_e, "core.sandbox.system_office_rewrite")
        return str(command or ""), []


def _office_rewrite(command: str, launcher: str | None, powershell: bool) -> tuple[str, list]:
    text = str(command or "")
    if "office" not in text.lower():
        return text, []
    found = [launcher]

    def lw(word: str) -> str:                          # the launcher is looked for only when a call is rewritten
        if found[0] == "":
            found[0] = _default_launcher()
        return _launcher_word(word, found[0], powershell)

    edits: list = []                                   # (start, end, new text)
    named: list = []

    for cmd in _scan(text):
        words = cmd["words"]
        if not words:
            continue
        for s, e, w in words:                          # VAR=/Applications/.../soffice before the program
            if not re.match(r"[A-Za-z_]\w*=", w):
                break
            name, _, val = w.partition("=")
            if office_binary(val):
                edits.append((s, e, f"{name}={lw(val)}"))
                named.append(val)
        k = _program(words)
        if k >= len(words):
            continue
        s, e, prog = words[k]
        base = os.path.basename(prog.replace("\\", "/")).lower()
        if office_binary(prog):
            edits.append((s, e, lw(prog)))
            named.append(prog)
        elif base in _DECLARE:
            for ds, de, w in words[k + 1:]:
                name, eq, val = w.partition("=")
                if eq and office_binary(val):
                    edits.append((ds, de, f"{name}={lw(val)}"))
                    named.append(val)
        elif base == "open":                           # macOS: open -a LibreOffice [files] [--args args]
            app, files, args, j = "", [], [], k + 1
            while j < len(words):
                w = words[j][2]
                if w == "--args":
                    args = words[j + 1:]
                    break
                if re.fullmatch(r"-[A-Za-z]*a", w) or w == "-b":
                    app = words[j + 1][2] if j + 1 < len(words) else ""
                    j += 2
                    continue
                if w in ("--env", "--stdin", "--stdout", "--stderr", "-u"):
                    j += 2
                    continue
                if not w.startswith("-"):
                    files.append(words[j])
                j += 1
            if app and _lo_app(app):
                body = " ".join(text[a:b] for a, b, _ in args + files)
                edits.append((s, words[-1][1], lw("soffice") + (" " + body if body else "")))
                named.append(f"open -a {app}")
        elif base == "flatpak" and len(words) > k + 1 and words[k + 1][2] == "run":
            for j in range(k + 2, len(words)):
                if words[j][2].lower() == "org.libreoffice.libreoffice":
                    edits.append((s, words[j][1], lw("soffice")))
                    named.append("flatpak run org.libreoffice.LibreOffice")
                    break
                if not words[j][2].startswith("-"):
                    break
        elif base == "snap" and len(words) > k + 2 and words[k + 1][2] == "run" and \
                re.fullmatch(r"libreoffice(?:\.\w+)?", words[k + 2][2].lower()):
            edits.append((s, words[k + 2][1], lw("libreoffice")))
            named.append("snap run " + words[k + 2][2])
    if not edits:
        return text, []
    for s, e, new in sorted(edits, reverse=True):
        text = text[:s] + new + text[e:]
    return text, list(dict.fromkeys(named))


def _script_runs_office(body: str, shell: bool) -> bool:
    """A script (a heredoc, a -c string, a script file) that would start a LibreOffice by its path: a shell script
    that names one, or a Python, Node, Perl, Ruby or AppleScript one that names one and runs programs."""
    return bool(_LO_MENTION.search(body)) and (shell or bool(_RUNS.search(body)))


def system_office_refusal(command: str, recalc_tool: str = "", cwd=None) -> str:
    """A plain refusal when the command would start a LibreOffice installed on the computer in a way
    system_office_rewrite cannot change (a Python heredoc with subprocess and a LibreOffice.app path, `bash -c` with
    one, a script file that does it), else "". Commands that only name LibreOffice in text are left alone."""
    try:
        return _office_refusal(command, recalc_tool, cwd)
    except Exception as _e:  # noqa: BLE001 - a bug here must never stop the user's command
        swallowed(_e, "core.sandbox.system_office_refusal")
        return ""


def _office_refusal(command: str, recalc_tool: str, cwd) -> str:
    text = str(command or "")
    if cwd is None and not _LO_MENTION.search(text):
        return ""
    for cmd in _scan(text):
        words = cmd["words"]
        k = _program(words)
        if k >= len(words):
            continue
        base = os.path.basename(words[k][2].replace("\\", "/")).lower()
        base = base[:-4] if base.endswith(".exe") else base
        shell = base in _SHELLS
        if not (shell or _INTERP.match(base)):
            continue                                   # echo, grep, ls, cat > file: only text
        hit = any(_script_runs_office(text[a:b], shell) for a, b in cmd["here"])
        hit = hit or any(_script_runs_office(w, shell) for _, _, w in words[k + 1:])
        if not hit and cwd is not None:                # `python3 find_soffice.py`: the script file itself
            for _, _, w in words[k + 1:]:
                if w.startswith("-"):
                    continue
                p = Path(cwd) / os.path.expanduser(w)
                try:
                    if p.is_file() and p.stat().st_size < 512_000:
                        hit = _script_runs_office(p.read_text(encoding="utf-8", errors="replace"), shell)
                except (OSError, ValueError):
                    pass
                break
        if hit:
            return ("Not run: this starts the LibreOffice installed on the user's computer, which opens in their "
                    "Dock and can crash there. Use `soffice` instead (meshpool's own LibreOffice, already on PATH; "
                    "for example `soffice --convert-to xlsx --outdir out book.xlsx` recalculates a workbook)"
                    + (f", or {recalc_tool} to recalculate a workbook and read its values" if recalc_tool else
                       ", or the recalc_and_read tool when it is offered") + ".")
    return ""


def _office_profile(mac: bool = False) -> str | None:
    """A LibreOffice user profile for sandboxed commands, kept in ~/.cache so it is made once, not per command.
    LibreOffice writes its profile at every start. The usual one (~/.config/libreoffice, ~/Library/Application
    Support/LibreOffice) is read-only in the sandbox, so `soffice --convert-to` crashed at once with a
    DeploymentException. Its own bootstrap reads the UserInstallation variable from the environment; a command
    that passes -env:UserInstallation still wins. None when the user set the variable, or the folder cannot be made.
    Where ~/.cache is a link the sandbox does not follow (_in_place), it is in the temporary folder, which is open."""
    if os.environ.get("UserInstallation"):
        return None
    if not _in_place(str(Path.home() / ".cache"), elsewhere=not mac):
        import tempfile
        tmp = os.path.realpath(tempfile.gettempdir())
        if mac and not tmp.startswith(("/private/tmp", "/private/var/folders/")):
            tmp = "/private/tmp"
        d = os.path.join(tmp, f"meshpool-office-{os.getuid() if hasattr(os, 'getuid') else 0}")
        with contextlib.suppress(OSError):
            os.makedirs(d, mode=0o700, exist_ok=True)
        return d if mac or os.path.realpath(d) == d and os.path.isdir(d) else None
    d = Path.home() / ".cache" / "meshpool" / "sandbox-office-profile"
    if not d.is_dir():
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
    return os.path.realpath(d) if _in_place(str(d), elsewhere=not mac) else None


_PROFILE_SWEPT = [0.0]


def _command_profile(parent: str) -> str:
    """This command's own LibreOffice profile, inside the shared folder that the sandbox lets it write. Two sandboxed
    commands that start soffice at once never share one: the second found the first one's lock and could not reach
    that LibreOffice in another sandbox, so it exited with code 1 and made nothing (two chats, or sub-agents working
    in parallel). LibreOffice makes the folder at its first start (about 0.2 s), so a command that never starts it
    costs nothing. Folders more than two hours old are removed (about 0.5 MB each), at most every ten minutes."""
    import time
    import uuid
    now = time.time()
    if now - _PROFILE_SWEPT[0] > 600:
        _PROFILE_SWEPT[0] = now
        try:
            for p in Path(parent).glob("cmd-*"):
                if p.is_dir() and now - p.stat().st_mtime > 7200:
                    shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    return str(Path(parent) / f"cmd-{os.getpid()}-{uuid.uuid4().hex[:10]}")


def _sb(kind: str, path: str) -> str:
    """One path rule of a Seatbelt profile. A folder named `Q3 "final"` ended the string early: at best the profile did
    not parse and every command failed, at worst the rest of the name was read as a rule."""
    return "(" + kind + ' "' + path.replace("\\", "\\\\").replace('"', '\\"') + '")'


# What a Mac keeps in ~/Library/Caches where Linux has ~/.cache. By name: other apps' caches are not a command's to change.
_MAC_CACHES = ("pip", "go-build", "Yarn", "pnpm", "node-gyp", "typescript", "deno", "ms-playwright", "org.swift.swiftpm",
               "pypoetry", "uv")
# Files of the system a command writes to without changing anything: `echo x > /dev/stderr`, a terminal of its own.
_MAC_DEVICES = ('(literal "/dev/null") (literal "/dev/dtracehelper") (literal "/dev/stdout") (literal "/dev/stderr") '
                '(subpath "/dev/fd") (literal "/dev/ptmx") (regex #"^/dev/tty")')


def _seatbelt(root: Path, offline: bool, net: bool) -> tuple[str, str | None]:
    """(the Seatbelt profile for a command in root, the LibreOffice profile folder it may write). Seatbelt judges the
    real path of a file, links followed and spelled as the disk spells it, so every path here is that one: a rule for
    /var/tmp, which is a link, matched nothing. The last matching rule wins."""
    def real(paths) -> list[str]:
        return list(dict.fromkeys(p for p in (fsnames.realpath(x) for x in paths) if p != "/"))

    def allow(paths) -> str:
        return "(allow file-write* " + "".join(_sb("subpath", p) for p in paths) + ")" if paths else ""

    def deny(paths) -> str:
        """No change to these, and no moving a folder above one out of the way: `mv .git g; ...; mv g .git` changed
        .git/hooks under another name (bubblewrap's mounts cannot be moved)."""
        if not paths:
            return ""
        above = dict.fromkeys(str(a) for p in paths for a in Path(p).parents if str(a) != a.anchor)
        return "(deny file-write* " + "".join(_sb("subpath", p) for p in paths) + ")" + \
            "(deny file-write-unlink " + "".join(_sb("literal", a) for a in above) + ")"
    home = fsnames.realpath(Path.home())
    named = [os.path.abspath(x) for x in os.environ.get("MH_SANDBOX_WRITE", "").split(os.pathsep) if x]
    ws = real(p for p in (_writable(root, True) if offline else _writable(root))
              if p == str(root) or os.path.abspath(p) in named or _in_place(p, elsewhere=False))
    caches = os.path.join(home, "Library", "Caches")
    if os.path.isdir(caches):
        ws += [os.path.join(caches, n) for n in _MAC_CACHES]
    out = ["(version 1)(allow default)(deny file-write*)", "" if net else "(deny network*)",
           allow(ws + ["/private/tmp", "/private/var/folders"]), f"(allow file-write* {_MAC_DEVICES})"]
    fixed = "(deny file-write-unlink " + "".join(_sb("literal", w) for w in ws) + ")"
    data = _data_folder()
    data = fsnames.realpath(data) if data else ""
    if offline and home not in ("/", ""):               # nothing in home, but the folder itself and the caches
        out += [f"(deny file-write* {_sb('subpath', home)})", allow([w for w in ws if _under(w, home)])]
    if data and any(_under(data, w) for w in ws):
        # as for bwrap: meshpool's data folder (settings, permissions.json, hooks.json) is read-only when a writable
        # folder covers it, except the folders a command works in
        out += [deny([data]), allow([w for w in ws if _under(w, data) and (w != data or w == fsnames.realpath(root))])]
    prof = _office_profile(mac=True)
    if prof and _under(prof, home):
        out.append(allow(real([prof])))
    if offline:                                         # last, so nothing above undoes them
        hd, hf = _hidden(root)
        if hd or hf:
            out.append("(deny file-read* " + "".join(_sb("subpath", d) for d in hd) +
                       "".join(_sb("literal", f) for f in hf) + ")")
        out.append(deny(real(_locked(root))))
    # the open folders themselves cannot be removed and replaced by a link to somewhere else (bubblewrap's mounts cannot)
    return "".join(out) + fixed, prof


def wrap(argv: list[str], root, platform: str | None = None, which=None, cwd=None, mode: str | None = None,
         offline: bool = False, force: bool = False, no_net: bool = False) -> list[str]:
    """argv, wrapped so it can only write where it should. Unchanged when the sandbox is off or unavailable (with a
    notice, once, when it was wanted). offline: no network for this command (one that ran without a question).
    force: sandboxed whenever this computer can, whatever MH_SANDBOX says (code meshpool runs on its own, such as a
    saved tool's tests, never needs the user's own commands to be unsandboxed). no_net: the chat has the internet
    off (offline.py): no network for this command, with the writable places left as they are."""
    if not force and not requested(mode):
        return (net_cut(argv, platform, which) or argv) if no_net else argv   # Full access: no network all the same
    plat = platform or sys.platform
    root = fsnames.real(root)
    net = network_allowed() and not offline and not no_net
    bw = bwrap_program(which) if plat.startswith("linux") else ""
    if bw:
        out = [bw, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--die-with-parent", "--unshare-pid"]
        if not net:
            out.append("--unshare-net")
        # by where they are: bubblewrap does not start when it is told to mount on a link (~/.cache on another disk)
        ws = list(dict.fromkeys(os.path.realpath(w) for w in (_writable(root, True) if offline else _writable(root))))
        for w in ws:
            out += ["--bind", w, w]
        if offline:
            home = os.path.realpath(str(Path.home()))
            if home not in ("/", "") and os.path.isdir(home):
                out += ["--ro-bind", home, home]        # nothing in home is writable, wherever it sits (even in /tmp)
                for w in ws:
                    if _under(os.path.realpath(w), home):
                        out += ["--bind", w, w]          # ...but the folder itself and ~/.cache
        data = _data_folder()
        if data and any(_under(data, os.path.realpath(w)) for w in ws):
            # meshpool's own data folder (~/.local/share/meshpool, inside the writable ~/.local) holds the settings
            # (MH_SANDBOX itself), permissions.json, hooks.json and mcp.json: a command that writes them turns the
            # sandbox off or approves its own next commands. Read-only, except the folders a command works in.
            out += ["--ro-bind", data, data]
            for w in ws:
                rw = os.path.realpath(w)
                if _under(rw, data) and (rw != data or rw == str(root)):
                    out += ["--bind", w, w]
        prof = _office_profile()
        if prof:
            out += ["--bind", prof, prof, "--setenv", "UserInstallation", Path(_command_profile(prof)).as_uri()]
        if offline:                                     # last, so no bind above undoes them
            hd, hf = _hidden(root)
            for d in hd:
                out += ["--tmpfs", d]
            for f in hf:
                out += ["--ro-bind", "/dev/null", f]
            for p in _locked(root):
                out += ["--ro-bind", p, p]
        return out + ["--chdir", str(Path(cwd).resolve() if cwd else root), "--"] + argv
    if plat == "darwin" and (which or shutil.which)("sandbox-exec"):
        profile, prof = _seatbelt(root, offline, net)
        if prof:
            return ["sandbox-exec", "-p", profile, "/usr/bin/env",
                    f"UserInstallation={Path(_command_profile(prof)).as_uri()}"] + argv
        return ["sandbox-exec", "-p", profile] + argv
    _say("unavailable", unavailable_notice(plat))
    return (net_cut(argv, plat, which) or argv) if no_net else argv


_CUTS: dict = {}                     # a prefix that takes the network away -> it starts on this computer


def _cut_starts(prefix: list[str]) -> bool:
    key = tuple(prefix)
    if key not in _CUTS:
        try:
            r = subprocess.run(prefix + ["true"], capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
            _CUTS[key] = r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _CUTS[key] = False
    return _CUTS[key]


def _cut_prefix(platform: str | None = None, which=None) -> list[str] | None:
    """The command that runs another with no network and nothing else changed (files stay as writable as they
    were), or None when this computer has none. Linux: bubblewrap with the whole system bound as it is and its own
    empty network, else `unshare --net` (in a user namespace unless meshpool runs as root). macOS: sandbox-exec
    with a profile that only denies the network. Windows has no way to do this without administrator rights."""
    plat = platform or sys.platform
    w = which or shutil.which
    if plat.startswith("linux"):
        cands = []
        bw = bwrap_program(which)
        if bw:
            cands.append([bw, "--dev-bind", "/", "/", "--unshare-net", "--die-with-parent", "--"])
        if w("unshare"):
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                cands.append(["unshare", "--net", "--"])
            cands.append(["unshare", "--user", "--map-current-user", "--net", "--"])
            cands.append(["unshare", "--user", "--map-root-user", "--net", "--"])
        for c in cands:
            if which is not None or _cut_starts(c):     # a `which` from a test is taken at its word
                return c
        return None
    if plat == "darwin" and w("sandbox-exec"):
        return ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
    return None


def net_cut(argv: list[str], platform: str | None = None, which=None) -> list[str] | None:
    """argv with no network (the internet is off for the chat) and nothing else changed, or None when this computer
    cannot take a command off the network (then offline.screen and offline.deny_env do what they can)."""
    pre = _cut_prefix(platform, which)
    return pre + list(argv) if pre else None


def can_cut_net(platform: str | None = None) -> bool:
    return _cut_prefix(platform) is not None
