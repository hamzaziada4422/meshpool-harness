"""A short report of how this copy of meshpool is set up, for the person to paste into a problem report.

Made on this computer and shown to the person before they copy it; nothing here sends anything anywhere. It holds the
version, the system, the model service's host (never the key), whether a key is saved, the default model, the data
folder, free disk space, the kinds of error the app carried on after (core/swallowed.py: place and kind, never the
message) and the last lines of the app log. No chat content. Every line goes through both secret
removers, the saved key itself is cut out if it appears, the home folder is shown as ~, and personal data
(emails, phone numbers, card and social security numbers) is hidden."""
from __future__ import annotations

import errno
import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path

from meshpool_harness import config as C

LOG_LINES = 60
_MAX_LINE = 400
_PRINTABLE_ESCAPE = re.compile(r"\\u00([2-6][0-9a-fA-F]|7[0-9a-eA-E])")


def _no_keys(s: str, key: str) -> str:
    from meshpool_harness.redact import HIDDEN, _PATTERNS, _ASSIGN, _BEARER, _URL_PASS
    if key and len(key) >= 6:
        s = s.replace(key, HIDDEN)
    for p in _PATTERNS:                       # the remover's own patterns, applied even when MH_REDACT=0
        s = p.sub(HIDDEN, s)
    s = _BEARER.sub(lambda m: m.group(1) + HIDDEN, s)
    s = _ASSIGN.sub(lambda m: m.group(1) + HIDDEN, s)
    s = _URL_PASS.sub(lambda m: m.group(1) + HIDDEN + m.group(3), s)
    s = C.redact_secrets(s) or s
    return re.sub(r"([?&](?:k|key|token|access_token)=)[^&\s]+", r"\1" + HIDDEN, s)   # one-time links and query keys


def _clean(text: str, key: str = "", cut: bool = False) -> str:
    """cut: text is the beginning of a longer line, so its end may be half of an address or a number."""
    from meshpool_harness.redact import scrub_personal
    s = _no_keys(str(text), key)
    home = str(Path.home())
    if len(home) > 1:
        s = s.replace(home, "~")
    # People paste this report into public issues.
    if "\\u00" in s:                           # an address written as pat\\u0040...; after the keys, whose values end at a space
        s = _no_keys(_PRINTABLE_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), s), key)
    if cut:                                    # half of one is not recognised: the last word goes, and figures before it
        s = re.sub(r"[\d\s().+-]+\Z", "", re.sub(r"[^\s\"'<>,;|]+\Z", "", s))
    return scrub_personal(s)


def _log_line(line: str, key: str) -> str:
    """The beginning of line, cut before it is cleaned: a cut behind the cleaning would show more of the line than was looked at."""
    return _clean(line[:_MAX_LINE], key, cut=len(line) > _MAX_LINE) or ("(one long word)" if line.strip() else "")


def _free(path: Path) -> str:
    try:
        return f"{shutil.disk_usage(path).free / 1e9:.1f} GB free"
    except OSError:
        return "free space unknown"


def _log_tail(path: Path, n: int = LOG_LINES) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            start = max(0, f.tell() - 64_000)
            f.seek(start)
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    return lines[1 if start else 0:][-n:]                    # the first line may be the end of a longer one


def _when(first: float, last: float) -> str:
    a, b = (time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) for t in (first, last))
    return a if a == b else f"{a} to {b[11:] if a[:10] == b[:10] else b}"


def _carried_on() -> list[str]:
    """One line for each kind of error the app carried on after. Commas, no colon: a remover takes what stands behind
    "refresh_token:" for a secret."""
    from meshpool_harness.core import swallowed as SW
    got = SW.recent()
    if not got:
        return ["Errors the app carried on after: none since it started"]
    out = [f"Errors the app carried on after, newest first ({len(got)}{', older ones are dropped' if len(got) >= SW.KINDS else ''}):"]
    for r in got:
        no = f" {errno.errorcode.get(r['errno'], r['errno'])}" if r["errno"] else ""
        at = f"{r['file']} line {r['line']}, " if r["file"] else ""
        out.append(f"{r['where'] or 'no name'}, {r['error'] or 'error'}{no}, {at}"
                   f"{r['count']} time{'' if r['count'] == 1 else 's'}, {_when(r['first'], r['last'])}")
    return out


def report() -> str:
    import meshpool_harness as MH
    from meshpool_harness import providers as PV
    try:
        C.load_into_env()
    except Exception as e:  # noqa: BLE001 - an unreadable settings file is itself worth reporting
        settings_note = f"could not be read ({type(e).__name__})"
    else:
        settings_note = "read"
    try:
        key, base = PV.key(), PV.key_base()
    except Exception:  # noqa: BLE001 - the report still helps without the endpoint lines
        key, base = "", ""
    try:
        model = PV.configured_model()
    except Exception:  # noqa: BLE001
        model = "unknown"
    home = C.home()
    log = C.runs_dir() / "app.log"
    rows = [
        f"meshpool {MH.__version__} ({'installed app' if C.packaged() else 'from source'})",
        f"System: {platform.platform()} ({platform.machine() or 'unknown machine'})",
        f"Python: {sys.version.split()[0]}",
        f"Model service: {PV.host(base) if base else 'not set'}",
        f"Key saved: {'yes' if key else 'no'}",
        f"Default model: {model}",
        f"Data folder: {home} ({_free(home)})",
        f"Debug log lines: {'on' if os.environ.get('MH_DEBUG') == '1' else 'off'}",
        f"Settings file: {settings_note}",
        "",
        *_carried_on(),
        "(Only the app itself. A build notes its own in the trace.jsonl of its folder; helper programs are not in here.)",
        "",
    ]
    tail = _log_tail(log)
    rows.append(f"Last {len(tail)} lines of {log.name}:" if tail else f"{log.name}: empty or not found")
    return "\n".join([_clean(r, key) for r in rows] + [_log_line(ln, key) for ln in tail]) + "\n"
