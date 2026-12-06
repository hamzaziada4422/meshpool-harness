"""`soffice` and `libreoffice` for the agents' shells: meshpool's one LibreOffice (office_runtime).

Usage: the same as soffice (`soffice --headless --convert-to pdf --outdir out file.docx`). office_launcher_dir() puts a
small program by each name first on every agent's PATH (meshpool's own shell, Hermes, Pi, Codex, OpenCode), in place of
LibreOffice's program folder.

Every conversion an agent types goes to office_runtime.convert, so it shares the app session's one LibreOffice, its
pre-started profile (bundled fonts, recalculate on load, no recovery), its cache and the job's counters with meshpool's
own tools, instead of starting a LibreOffice of its own with a fresh profile each time (Dec 2026 office audit):
  - `--convert-to <target> [--outdir <dir>] [--infilter=<filter>] files...`, with any of the start flags that change
    nothing for a conversion (--headless, --norestore, --nologo, ...) and an -env:UserInstallation, which the runtime
    replaces with its own profile. A workbook converted to a workbook format is recalculated (what Hermes Agent's
    xlsx_recalc.py relies on).
  - `--cat files...`: the text of each file (a workbook as CSV), through a conversion.
  - `--version`, `--help`: answered without starting LibreOffice.
Anything else (opening a window, a macro, printing, --accept) is refused with a plain reason: nothing outside
office_runtime starts LibreOffice (tests/test_office_single_owner.py), and an agent's shell has no window to show.
LibreOffice's program folder stays off PATH: it holds LibreOffice's own python (python.exe on Windows), which a
`python` typed in the shell would otherwise run, without the packages the agent expects.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]                 # the folder that holds meshpool_harness
TIMEOUT_S = 900.0
# lines LibreOffice prints on every run that mean nothing for a conversion: a model reading them reported "LibreOffice's
# Java is failing" (meshpool's LibreOffice ships without Java on purpose)
NOISE = ("failed to launch javaldx", "failed to read path from javaldx", "java may not function correctly")
# flags that only say how LibreOffice starts: they change nothing for a conversion the runtime runs on its own LibreOffice
START_FLAGS = {"headless", "invisible", "norestore", "nologo", "nodefault", "nolockcheck", "nofirststartwizard",
               "minimized", "nocrashreport", "quickstart=no"}
SHEETS = {".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".fods", ".csv"}
SHEET_TARGETS = {"xlsx", "xlsm", "xls", "ods", "fods", "csv"}
ONLY = ("meshpool's soffice runs conversions only: `soffice --headless --convert-to <format> [--outdir <folder>] "
        "<files>` or `soffice --cat <file>`; it opens no window and runs no macro or print job")


def quiet(text: str) -> str:
    """LibreOffice's output without the lines in NOISE."""
    return "".join(ln for ln in str(text or "").splitlines(keepends=True) if not any(n in ln for n in NOISE))


def _value(args: list[str], i: int, val: str) -> tuple[str | None, int]:
    if val:
        return val, i
    return (args[i + 1], i + 1) if i + 1 < len(args) else (None, i)


def parse(args: list[str]) -> dict | None:
    """{"mode": convert | cat | version | help, "to", "outdir", "infilter", "files"} for a command meshpool runs through
    office_runtime; None for anything else."""
    out = {"mode": "", "to": "", "outdir": "", "infilter": "", "files": []}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith(("-env:", "--env:")):
            if not a.split(":", 1)[1].startswith("UserInstallation="):
                return None
            i += 1                                       # the runtime uses its own pre-started profile
            continue
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            a = "-" + a                                  # LibreOffice's one-dash spelling
        key, _, val = a.partition("=")
        if key in ("--convert-to", "--outdir", "--infilter"):
            v, i = _value(args, i, val)
            if v is None:
                return None
            if key == "--convert-to":
                if out["mode"] not in ("", "convert"):
                    return None
                out["mode"], out["to"] = "convert", v
            else:
                out[key[2:]] = v
        elif key == "--cat":
            if out["mode"] not in ("", "cat"):
                return None
            out["mode"] = "cat"
        elif key in ("--version", "--help", "--h") and len(args) == 1:
            out["mode"] = "version" if key == "--version" else "help"
        elif a.startswith("--") and a[2:] in START_FLAGS:
            pass
        elif a.startswith("-") or a.startswith(("macro:", "vnd.sun.star.script:")):
            return None                                  # --print-to-file, --accept, --show, a macro...
        else:
            out["files"].append(args[i])
        i += 1
    if out["mode"] in ("convert", "cat") and not out["files"]:
        return None
    return out if out["mode"] else None


def timeout_s() -> float:
    try:
        return max(30.0, float(os.environ.get("MH_SOFFICE_TIMEOUT", TIMEOUT_S)))
    except ValueError:
        return TIMEOUT_S


def _version(exe: str) -> str:
    from meshpool_harness import office_runtime
    source = office_runtime.resolve()[1]
    if source == "bundled":
        return f"LibreOffice {office_runtime.VERSION} (meshpool's bundled copy)"
    return f"LibreOffice at {exe} ({source or 'system'}), run through meshpool's office runtime"


def _here(p: str) -> Path:
    q = Path(p).expanduser()
    return q if q.is_absolute() else Path.cwd() / q


def main(argv: list[str]) -> int:
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    from meshpool_harness import office_runtime
    cmd = parse(list(argv[1:]))
    if cmd is None:
        print(f"soffice: {ONLY}. To convert a file, use that command or the convert_document tool.", file=sys.stderr)
        return 2
    if cmd["mode"] == "help":
        print(ONLY + ".")
        return 0
    exe = office_runtime.find_soffice()
    if not exe:
        print(f"soffice: {office_runtime.unavailable_reason() or 'LibreOffice is not available'}", file=sys.stderr)
        return 1
    if cmd["mode"] == "version":
        print(_version(exe))
        return 0
    rc = 0
    for name in cmd["files"]:
        src = _here(name)
        if not src.is_file():
            print(f"soffice: {name}: there is no such file", file=sys.stderr)
            rc = 1
            continue
        sheet = src.suffix.lower() in SHEETS
        try:
            if cmd["mode"] == "cat":
                with tempfile.TemporaryDirectory(prefix="meshpool-soffice-") as tmp:
                    made = office_runtime.convert(src, "csv" if sheet else "txt:Text (encoded):UTF8", tmp,
                                                  timeout=timeout_s())
                    sys.stdout.write(made.read_text(encoding="utf-8", errors="replace"))
                continue
            to = cmd["to"]
            recalc = sheet and to.split(":", 1)[0].lower() in SHEET_TARGETS
            made = office_runtime.convert(src, to, _here(cmd["outdir"] or "."), timeout=timeout_s(), recalc=recalc,
                                          infilter=cmd["infilter"])
            print(f"convert {src} -> {made}")
        except office_runtime.Unavailable as e:
            print(f"soffice: {e}", file=sys.stderr)
            return 1
        except office_runtime.ConvertFailed as e:      # the runtime restarted LibreOffice once and tried again
            print(f"soffice: {e}", file=sys.stderr)
            rc = 1
        except OSError as e:
            print(f"soffice: {src.name}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
