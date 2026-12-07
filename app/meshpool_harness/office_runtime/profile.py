"""The one LibreOffice profile meshpool runs with: made once per LibreOffice build and settings version, under
<home>/office/profile-<id>, and started once before first use so LibreOffice never restarts itself on a first start.

What it carries:
- the bundled fonts and a substitution table, so Segoe UI is drawn with Selawik (same metrics) on every computer;
- recalculate on load for OOXML and ODF (0 = always): a workbook is never checked against the values cached in it;
- no document recovery and no autosave: a killed conversion leaves nothing that a later start offers to restore.

The pristine copy is never run directly. Each runner (the broker, or a process working without it) takes its own
working copy (working_copy), which is thrown away after a crash or kill and copied afresh from the pristine one.
Bump VERSION when the settings change: a new profile is built next to the old one and the old one is removed.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

VERSION = 2
INIT_TIMEOUT_S = 180.0       # the first start after an install is slow on a Mac while it checks the bundle


def _settings_xml() -> str:
    from engines.forge.common import font_substitutes
    pairs = "".join(
        f'<item oor:path="/org.openoffice.Office.Common/Font/Substitution/FontPairs"><node oor:name="_{i}" '
        f'oor:op="replace"><prop oor:name="Always" oor:op="fuse"><value>true</value></prop>'
        f'<prop oor:name="OnScreenOnly" oor:op="fuse"><value>false</value></prop>'
        f'<prop oor:name="ReplaceFont" oor:op="fuse"><value>{a}</value></prop>'
        f'<prop oor:name="SubstituteFont" oor:op="fuse"><value>{b}</value></prop></node></item>'
        for i, (a, b) in enumerate(font_substitutes().items()))

    def prop(path, name, value):
        return (f'<item oor:path="{path}"><prop oor:name="{name}" oor:op="fuse"><value>{value}</value></prop>'
                f'</item>')
    return (prop("/org.openoffice.Office.Common/Font/Substitution", "Replacement", "true") + pairs
            # recalculate every formula on load: by default LibreOffice keeps the values cached in an xlsx
            + prop("/org.openoffice.Office.Calc/Formula/Load", "OOXMLRecalcMode", "0")
            + prop("/org.openoffice.Office.Calc/Formula/Load", "ODFRecalcMode", "0")
            + prop("/org.openoffice.Office.Recovery/RecoveryInfo", "Enabled", "false")
            + prop("/org.openoffice.Office.Recovery/AutoSave", "Enabled", "false")
            + prop("/org.openoffice.Office.Common/Misc", "FirstRun", "false")
            + prop("/org.openoffice.Office.Common/Misc", "ShowTipOfTheDay", "false"))


_HEAD = ('<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry" '
         'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">')


def write_files(profile: Path) -> None:
    """The fonts and the settings file of a profile (also used for a profile LibreOffice has not started yet)."""
    try:
        here = Path(__file__).resolve().parents[2] / "engines" / "forge" / "fonts"
        fonts = profile / "user" / "fonts"
        fonts.mkdir(parents=True, exist_ok=True)
        for f in here.glob("*.ttf"):
            shutil.copy2(f, fonts / f.name)
        (profile / "user" / "registrymodifications.xcu").write_text(_HEAD + _settings_xml() + "</oor:items>",
                                                                   encoding="utf-8")
    except OSError:                                        # the conversion still runs, with the system's fonts
        pass


def _ensure_settings(profile: Path) -> None:
    """LibreOffice rewrites registrymodifications.xcu when it exits; put back any of our settings it dropped."""
    xcu = profile / "user" / "registrymodifications.xcu"
    try:
        text = xcu.read_text(encoding="utf-8")
    except OSError:
        text = _HEAD + "</oor:items>"
    if "OOXMLRecalcMode" in text and "SubstituteFont" in text and "RecoveryInfo" in text:
        return
    end = text.rfind("</oor:items>")
    text = (text[:end] if end >= 0 else text) + _settings_xml() + "</oor:items>"
    try:
        xcu.write_text(text, encoding="utf-8")
    except OSError:
        pass


def profile_id(exe: str) -> str:
    """VERSION plus what makes a profile specific: the LibreOffice build (path, size, mtime) and the font table."""
    from engines.forge.common import font_substitutes
    try:
        st = os.stat(exe)
        sig = repr((VERSION, os.path.realpath(exe), st.st_size, st.st_mtime_ns, sorted(font_substitutes().items())))
    except OSError:
        sig = repr((VERSION, exe))
    return f"v{VERSION}-{hashlib.sha256(sig.encode()).hexdigest()[:10]}"


_ROOTS: dict = {}
_ROOTS_LOCK = threading.Lock()


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        # a name of its own per call: with one name per process, two threads probing at once removed each other's
        # file, and the loser took the folder for read-only and moved this process's office folder to the temp one
        probe = d / f".write-{os.getpid()}-{threading.get_ident()}-{secrets.token_hex(4)}"
        probe.write_bytes(b"")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def root() -> Path:
    """<home>/office: the profiles, the cache, the broker's files. Where that cannot be written (a command sandbox that
    lets the agent write only its project), a private folder in the temporary directory instead, so a conversion
    run inside the sandbox still has a profile and a cache."""
    from meshpool_harness import config as C
    want = C.home() / "office"
    got = _ROOTS.get(want)
    if got is None:
        with _ROOTS_LOCK:                                # decided once per process, by one thread
            got = _ROOTS.get(want)
            if got is None:
                got = want
                if not _writable(want):
                    uid = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
                    alt = Path(tempfile.gettempdir()) / f"meshpool-office-{uid}"
                    if _writable(alt):
                        got = alt
                _ROOTS[want] = got
    return got


def pristine(exe: str) -> Path:
    """The pristine profile for exe, built once (under a lock, so two processes never build it at once) and started
    once with --terminate_after_init. Older profiles of other versions are removed."""
    from meshpool_harness.office_runtime import locks, proc
    pid = profile_id(exe)
    base = root()
    dest = base / f"profile-{pid}"
    if (dest / ".ready").is_file():
        return dest
    base.mkdir(parents=True, exist_ok=True)
    with locks.held(base / "profile.lock", timeout=INIT_TIMEOUT_S * 2):
        if (dest / ".ready").is_file():
            return dest
        tmp = Path(tempfile.mkdtemp(prefix=f"profile-{pid}.", dir=str(base)))
        write_files(tmp)
        from meshpool_harness.office_runtime import session
        try:
            if session.real_office(exe):                   # not a stand-in script (tests): start it once
                proc.run_soffice([exe, f"-env:UserInstallation={tmp.as_uri()}", "--headless", "--norestore", "--nologo",
                                 "--nodefault", "--nolockcheck", "--terminate_after_init"], INIT_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            pass                                            # still usable: LibreOffice finishes it on first use
        _ensure_settings(tmp)
        for junk in ("user/.lock", ".lock"):
            (tmp / junk).unlink(missing_ok=True)
        (tmp / ".ready").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        shutil.rmtree(dest, ignore_errors=True)
        try:
            os.replace(tmp, dest)
        except OSError:
            if not (dest / ".ready").is_file():
                raise
            shutil.rmtree(tmp, ignore_errors=True)
        for old in base.glob("profile-v*"):
            if old.name != dest.name and old.is_dir() and not old.name.startswith(f"profile-{pid}"):
                shutil.rmtree(old, ignore_errors=True)
    return dest


def working_copy(exe: str, where: Path | None = None) -> Path:
    """A copy of the pristine profile for one runner to use: under `where` when given (the broker's own folder),
    else a new temporary folder (removed by the caller)."""
    src = pristine(exe)
    dest = Path(where) if where else Path(tempfile.mkdtemp(prefix="meshpool-lo-"))
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".lock", "*.lock", ".ready"))
    return dest
