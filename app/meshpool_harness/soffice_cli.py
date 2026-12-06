"""`soffice` and `libreoffice` for the agents' shells: meshpool's own LibreOffice, run the way Hermes Agent runs it.

Usage: the same as soffice (`soffice --headless --convert-to pdf --outdir out file.docx`). office_launcher_dir() puts a
small program by each name first on every agent's PATH (meshpool's own shell, Hermes, Pi, Codex, OpenCode), in place of
LibreOffice's program folder.

Hermes Agent's office skills never fail on LibreOffice because they use it in one narrow way (skills/productivity,
xlsx_recalc.py and pptx_render.py, MIT): only the plain `soffice --headless --convert-to` command, never LibreOffice's
own Python or its UNO bridge, each run with a fresh home and profile of its own and a minimal environment, so a
LibreOffice the user has open, a profile from another version, or the calling program's Python settings never get in
its way. This does the same for every command an agent types:
  - its own fresh profile (-env:UserInstallation) unless the command or the sandbox gives one, removed afterwards
  - the clean environment (lo_run.soffice_env: no PYTHONHOME, PYTHONPATH, DYLD_* or LD_PRELOAD from meshpool's Python)
  - --norestore, and --headless whenever the command converts or prints, so no window or recovery dialog waits
  - on a Mac, the download mark cleared and a slow first start given one more try (lo_run.run_soffice)
  - meshpool's bundled fonts in that profile, so the result matches what meshpool's own tools draw
LibreOffice's program folder stays off PATH: it holds LibreOffice's own python (python.exe on Windows), which a
`python` typed in the shell would otherwise run, without the packages the agent expects.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]                 # the folder that holds meshpool_harness
HEADLESS_WHEN = ("--convert-to", "--cat", "--print-to-file", "-convert-to", "-cat", "-print-to-file")
TIMEOUT_S = 900.0
# lines LibreOffice prints on every run that mean nothing for a conversion: a model reading them reported "LibreOffice's
# Java is failing" (meshpool's LibreOffice ships without Java on purpose)
NOISE = ("failed to launch javaldx", "failed to read path from javaldx", "java may not function correctly")


def quiet(text: str) -> str:
    """LibreOffice's output without the lines in NOISE."""
    return "".join(ln for ln in str(text or "").splitlines(keepends=True) if not any(n in ln for n in NOISE))


def build(exe: str, args: list[str], profile: str | None) -> list[str]:
    """The command line that runs: exe, a profile of its own when none is given, --norestore, --headless when the
    command converts or prints, then the agent's own arguments unchanged."""
    out = [exe]
    if profile and not any(a.startswith(("-env:UserInstallation=", "--env:UserInstallation=")) for a in args):
        out.append(f"-env:UserInstallation={Path(profile).as_uri()}")
    if "--norestore" not in args and "-norestore" not in args:
        out.append("--norestore")
    if any(a.split("=", 1)[0] in HEADLESS_WHEN for a in args) and "--headless" not in args and "-headless" not in args:
        out.append("--headless")
    return out + list(args)


def _profile_base() -> str | None:
    """The folder the sandbox made writable for LibreOffice profiles (UserInstallation, a file: URL or a path), or None
    for the system temporary folder."""
    v = os.environ.get("UserInstallation", "").strip()
    if not v:
        return None
    if v.startswith("file:"):
        from urllib.parse import unquote, urlparse
        u = urlparse(v)
        v = unquote(u.path)
        if os.name == "nt" and v.startswith("/") and len(v) > 2 and v[2] == ":":
            v = v[1:]
    try:
        Path(v).mkdir(parents=True, exist_ok=True)
        return v if os.access(v, os.W_OK) else None
    except OSError:
        return None


def timeout_s() -> float:
    try:
        return max(30.0, float(os.environ.get("MH_SOFFICE_TIMEOUT", TIMEOUT_S)))
    except ValueError:
        return TIMEOUT_S


def main(argv: list[str]) -> int:
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from meshpool_harness import lo_run, office_runtime
    exe = office_runtime.find_soffice()
    if not exe:
        print(f"soffice: {office_runtime.unavailable_reason() or 'LibreOffice is not available'}", file=sys.stderr)
        return 1
    args = list(argv[1:])
    # Every command gets a profile of its own, passed with -env:UserInstallation. In the sandbox it is made inside
    # the folder the sandbox made writable (core/sandbox.py sets UserInstallation to it): soffice_env() drops that
    # variable, so relying on it put LibreOffice on the default profile, which the sandbox forbids writing (it
    # crashed), and parallel commands would share one profile, which LibreOffice locks.
    base = _profile_base()
    own = tempfile.mkdtemp(prefix="meshpool-soffice-", dir=base)
    try:
        try:
            from meshpool_harness.office_runtime import profile as P
            P.write_files(Path(own))
        except Exception:  # noqa: BLE001 - fonts are a nicety; the conversion runs without them
            pass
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
    finally:
        shutil.rmtree(own, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
