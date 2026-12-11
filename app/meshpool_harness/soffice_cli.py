"""`soffice` and `libreoffice` for the agents' shells: meshpool's own LibreOffice, run the way Hermes Agent runs it.

Usage: the same as soffice (`soffice --headless --convert-to pdf --outdir out file.docx`). office_launcher_dir() puts a
small program by each name first on every agent's PATH (meshpool's own shell, Hermes, Pi, Codex, OpenCode), in place of
LibreOffice's program folder.

Hermes Agent's office skills (skills/productivity, xlsx_recalc.py and pptx_render.py, MIT) use LibreOffice in one
narrow way: only the plain `soffice --headless --convert-to` command, never LibreOffice's own Python or its UNO bridge,
each run with a fresh profile of its own and a minimal environment, so a LibreOffice the user has open, a profile from
another version, or the calling program's Python settings never get in its way. They do nothing when it crashes or
when many runs start at once; lo_run.run_soffice adds both (a crash run again in a new profile, lo_run.gate). This does
the same for every command an agent types:
  - its own fresh profile (-env:UserInstallation) unless the command or the sandbox gives one, removed afterwards
  - the clean environment (lo_run.soffice_env: no PYTHONHOME, PYTHONPATH, DYLD_* or LD_PRELOAD from meshpool's Python)
  - --norestore, and --headless on every command, so no window or recovery dialog waits
  - on a Mac, the download mark cleared and a slow first start given one more try (lo_run.run_soffice)
  - meshpool's bundled fonts in that profile, so the result matches what meshpool's own tools draw
LibreOffice's program folder stays off PATH: it holds LibreOffice's own python (python.exe on Windows), which a
`python` typed in the shell would otherwise run, without the packages the agent expects.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


APP = Path(__file__).resolve().parents[1]                 # the folder that holds meshpool_harness
TIMEOUT_S = 900.0
# lines LibreOffice prints on every run that mean nothing for a conversion: a model reading them reported "LibreOffice's
# Java is failing" (meshpool's LibreOffice ships without Java on purpose)
NOISE = ("failed to launch javaldx", "failed to read path from javaldx", "java may not function correctly")


def quiet(text: str) -> str:
    """LibreOffice's output without the lines in NOISE."""
    return "".join(ln for ln in str(text or "").splitlines(keepends=True) if not any(n in ln for n in NOISE))


def build(exe: str, args: list[str], profile: str | None) -> list[str]:
    """The command line that runs: exe, a profile of its own when none is given, --norestore, --headless (always: a
    macro or --accept run without it opened LibreOffice on screen, and crashed there), then the agent's own arguments
    unchanged."""
    out = [exe]
    if profile and not any(a.startswith(("-env:UserInstallation=", "--env:UserInstallation=")) for a in args):
        out.append(f"-env:UserInstallation={Path(profile).as_uri()}")
    if "--norestore" not in args and "-norestore" not in args:
        out.append("--norestore")
    if "--headless" not in args and "-headless" not in args:   # every command: meshpool never needs a window
        out.append("--headless")
    return out + list(args)


def timeout_s() -> float:
    try:
        return max(30.0, float(os.environ.get("MH_SOFFICE_TIMEOUT", TIMEOUT_S)))
    except ValueError:
        return TIMEOUT_S


PLAIN = ("--headless", "--norestore", "--nologo", "--invisible", "--nodefault", "--nolockcheck", "--calc", "--writer",
         "--impress", "--draw")


def plain_conversion(args: list[str]) -> tuple[str, str, list[str]] | None:
    """(format, out folder, files) when the command only converts files (`--convert-to fmt [--outdir d] files`, with
    the harmless switches in PLAIN and --infilter), else None."""
    to, out, files, i = "", ".", [], 0
    while i < len(args):
        a = args[i].replace("-convert-to", "--convert-to", 1) if args[i].startswith("-convert-to") else args[i]
        if a in PLAIN or a.lstrip("-") in (p.lstrip("-") for p in PLAIN) or a.startswith("--infilter="):
            pass
        elif a in ("--convert-to", "--outdir", "-outdir") and i + 1 < len(args):
            to, out = (args[i + 1], out) if a == "--convert-to" else (to, args[i + 1])
            i += 1
        elif a.startswith("--convert-to="):
            to = a.split("=", 1)[1]
        elif a.startswith("-"):
            return None
        else:
            files.append(a)
        i += 1
    return (to, out, files) if to and files else None


def _default_profiles() -> list[str]:
    """Where the user's own LibreOffice keeps its profile: macOS, Linux (and its snap and flatpak), Windows."""
    home = Path.home()
    cfg = os.environ.get("XDG_CONFIG_HOME") or str(home / ".config")
    out = [home / "Library" / "Application Support" / "LibreOffice", Path(cfg) / "libreoffice",
           home / "snap" / "libreoffice", home / ".var" / "app" / "org.libreoffice.LibreOffice"]
    if os.environ.get("APPDATA"):
        out.append(Path(os.environ["APPDATA"]) / "LibreOffice")
    return [os.path.normcase(os.path.realpath(str(p))).lower() for p in out]


def users_profile(arg: str) -> bool:
    """arg is -env:UserInstallation=... naming the user's own LibreOffice profile (or LibreOffice's default for it,
    $SYSUSERCONFIG). meshpool never runs in it: LibreOffice rewrites its profile at every start, and a crash there
    is the user's next start of their own LibreOffice asking to recover documents."""
    if not arg.lstrip("-").startswith("env:UserInstallation="):
        return False
    val = arg.split("=", 1)[1].strip().strip("'\"")
    if "$SYSUSERCONFIG" in val or "$ORIGIN" in val:
        return True
    if val.lower().startswith("file:"):
        from urllib.parse import unquote, urlparse
        val = unquote(urlparse(val).path)
        if re.match(r"/[A-Za-z]:", val):                # file:///C:/Users/...
            val = val[1:]
    p = os.path.normcase(os.path.realpath(os.path.expanduser(val))).lower()
    return any(p == d or p.startswith(d.rstrip(os.sep) + os.sep) for d in _default_profiles())


def nothing_to_do(args: list[str]) -> bool:
    """Only files and window switches: LibreOffice would open the files with no window and wait there for good
    (`open -a LibreOffice book.xlsx`, rewritten to this launcher by core/sandbox.py, or a bare `soffice book.xlsx`)."""
    return all((a.lstrip("-") in (p.lstrip("-") for p in PLAIN)) if a.startswith("-") else
               not (a.lower().startswith(("macro:", "vnd.sun.star", "slot:", "service:", ".uno:")) or "://" in a)
               for a in args)


def shared_run(exe: str, args: list[str]) -> bool:
    """A plain conversion in meshpool's shared LibreOffice (lo_shared.py), so an agent's soffice starts nothing new.
    True when every file was written; else nothing is said and the one-off run does the work (and says what failed)."""
    import time
    from meshpool_harness import lo_shared
    plan = plain_conversion(args)
    if plan is None or os.environ.get("UserInstallation"):
        return False                                   # anything else, or a sandboxed command: the one-off run
    to, out, files = plan
    ext = to.split(":", 1)[0]
    made = [Path(out) / (Path(f).stem + "." + ext) for f in files]
    t0 = time.time()
    if not lo_shared.run(exe, ["--headless", *args], os.getcwd(), timeout_s()):
        return False
    try:
        if not all(m.is_file() and m.stat().st_mtime >= t0 - 2 for m in made):
            return False
    except OSError:
        return False
    for f, m in zip(files, made):
        print(f"convert {Path(f).resolve()} -> {m.resolve()}")
    return True


def missing_outputs(args: list[str], t0: float) -> list[Path]:
    """For a plain conversion: the files it should have written that are not there (or are older than the run)."""
    plan = plain_conversion(args)
    if plan is None:
        return []
    to, out, files = plan
    made = [Path(out) / (Path(f).stem + "." + to.split(":", 1)[0]) for f in files]
    miss = []
    for m in made:
        try:
            if not (m.is_file() and m.stat().st_mtime >= t0 - 2):
                miss.append(m)
        except OSError:
            miss.append(m)
    return miss


# The guard: a small process that outlives this launcher only to stop its LibreOffice. LibreOffice runs in a process
# group of its own (lo_run kills it whole on a timeout), so a caller that kills this launcher (a kit script's timeout,
# subprocess.run(timeout=...): SIGKILL, which cannot be caught; a job the app stops) left it running with nothing to
# end it, its 900 s timer gone with the launcher: a LibreOffice in the Dock that never quit (M4 Mac, Dec 2026). The
# launcher tells the guard each group it starts and ends through a pipe; when the pipe closes before "done", the
# launcher is gone and the guard kills the groups still listed.
_GUARD = r"""
import os, signal, sys
r = int(sys.argv[1]); groups = set(); buf = b""
while True:
    try:
        d = os.read(r, 4096)
    except OSError:
        d = b""
    if not d:
        break
    buf += d
    *lines, buf = buf.split(b"\n")
    for line in lines:
        if line == b"done":
            sys.exit(0)
        if line[:1] in (b"+", b"-") and line[1:].isdigit():
            (groups.add if line[:1] == b"+" else groups.discard)(int(line[1:]))
for g in groups:
    try:
        os.killpg(g, signal.SIGKILL)
    except OSError:
        pass
"""


def _guard():
    """Start the guard (POSIX only) and return a function that tells it about LibreOffice runs, or None."""
    if os.name != "posix" or os.environ.get("MH_SOFFICE_NO_GUARD"):
        return None
    try:
        r, w = os.pipe()
        subprocess.Popen([sys.executable, "-I", "-c", _GUARD, str(r), f"launcher={os.getpid()}"], pass_fds=(r,), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r)
    except OSError as _e:
        swallowed(_e, "soffice_cli._guard")
        return None

    def tell(pid: int, started: bool) -> None:
        if pid is None:                        # the launcher is ending normally: the guard just exits
            text = b"done\n"
        else:
            text = (b"+" if started else b"-") + str(int(pid)).encode() + b"\n"
        try:
            os.write(w, text)
        except OSError:
            pass
    return tell


def main(argv: list[str]) -> int:
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from meshpool_harness import lo_run, office_runtime
    tell = _guard()
    if tell is not None:
        lo_run.WATCHERS.append(tell)
    try:
        return _main(argv, lo_run, office_runtime)
    finally:
        if tell is not None:
            tell(None, False)


def _main(argv: list[str], lo_run, office_runtime) -> int:
    exe = office_runtime.find_soffice()
    if not exe:
        print(f"soffice: {office_runtime.unavailable_reason() or 'LibreOffice is not available'}", file=sys.stderr)
        return 1
    args = list(argv[1:])
    if any(users_profile(a) for a in args):
        args = [a for a in args if not users_profile(a)]
        print("soffice: your own LibreOffice profile is left alone; this run uses a fresh profile of its own",
              file=sys.stderr)
    if nothing_to_do(args):
        print("soffice: nothing to do: meshpool's LibreOffice runs without a window, so it cannot open a file to look "
              "at. To recalculate or convert, use for example `soffice --convert-to xlsx --outdir out book.xlsx`.",
              file=sys.stderr)
        return 2
    if shared_run(exe, args):
        return 0
    # the sandbox gives each command a writable profile of its own (core/sandbox.py, UserInstallation): keep it
    own = None if os.environ.get("UserInstallation") else tempfile.mkdtemp(prefix="meshpool-soffice-")
    try:
        if own:
            try:
                from engines.forge.common import _profile_fonts
                _profile_fonts(Path(own))
            except Exception as _e:  # noqa: BLE001 - fonts are a nicety; the conversion runs without them
                swallowed(_e, "soffice_cli.main")
        import time
        t0 = time.time()
        try:
            r = lo_run.run_soffice(build(exe, args, own), timeout_s())
        except subprocess.TimeoutExpired:
            print(f"soffice: LibreOffice did not finish within {int(timeout_s())} seconds and was stopped",
                  file=sys.stderr)
            return 124
        except OSError as e:
            print(f"soffice: LibreOffice could not start: {e}", file=sys.stderr)
            return 1
        if r.stdout:
            sys.stdout.write(quiet(r.stdout))
        if r.stderr:
            sys.stderr.write(quiet(r.stderr))
        if r.returncode:
            print(f"soffice: {lo_run.failure_reason(r.returncode, r.stderr or r.stdout, exe)}", file=sys.stderr)
            return r.returncode
        missing = missing_outputs(args, t0)
        if missing:
            # LibreOffice exits 0 when it cannot open a file ("source file could not be loaded"): the agent's shell
            # took that as done (soak, Dec 2026: a cut-off .docx). A conversion that wrote nothing is an error here.
            print(f"soffice: {lo_run.failure_reason(0, r.stderr or r.stdout, exe)} (not written: "
                  f"{', '.join(m.name for m in missing)})", file=sys.stderr)
            return 1
        return 0
    finally:
        if own:
            shutil.rmtree(own, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
