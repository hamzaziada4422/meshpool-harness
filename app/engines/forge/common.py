"""Shared pieces for the forge measurers and validators: rule config, failure records, evidence IDs, LibreOffice,
font metrics. Nothing here calls a model."""
from __future__ import annotations

import contextlib
import copy
import functools
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml
from meshpool_harness.core.swallowed import swallowed

from .axis_ids import positive_axis_ids  # noqa: F401 - the chart writers take it from here

HERE = Path(__file__).resolve().parent
EMU_PER_IN = 914400

CHECKS_RAISE = False                # the test suite sets it: a fault in a check is an error there, never hidden


def a_check(empty):
    """A check reads the deck and says what is wrong with it. One that fails says nothing, and the build goes on: a
    chart written in an odd shape once stopped a finished deck in the reading of its figures (0.0.52, the first real
    build of the water cycle deck). What failed is in the log and in timeline.json."""
    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except Exception as e:  # noqa: BLE001 - see above
                if CHECKS_RAISE:
                    raise
                swallowed(e, f"forge.check.{fn.__name__}")
                print(f"CHECK {fn.__name__}: skipped ({type(e).__name__}: {str(e)[:200]})", file=sys.stderr)
                from engines.forge import timeline as _TL
                _TL.fallback(f"check {fn.__name__}", f"{type(e).__name__}: {e}")
                return empty()
        return run
    return deco


# ------------------------------------------------------------------ config
def _merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)


_RULES_CACHE: dict = {}
RULES_PARSES = [0]                  # how many times rules.yaml was parsed in this process (the tests count it)


def _base_rules() -> dict:
    """rules.yaml parsed once per process and again only when the file changes. Every check, measure and density step
    asked for it, and parsing it takes about 60 ms, so one check parsed it a dozen times."""
    f = HERE / "rules.yaml"
    st = f.stat()
    key = (st.st_mtime_ns, st.st_size)
    if _RULES_CACHE.get("key") != key:
        _RULES_CACHE["rules"] = yaml.safe_load(f.read_text())
        _RULES_CACHE["key"] = key
        RULES_PARSES[0] += 1
    return _RULES_CACHE["rules"]


def load_rules(override: str | dict | None = None) -> dict:
    """rules.yaml, deep-merged with an optional client override (path or dict). A fresh copy every time: callers
    change what they get."""
    rules = copy.deepcopy(_base_rules())
    if override:
        over = yaml.safe_load(Path(override).read_text()) if isinstance(override, (str, Path)) else override
        rules = _merge(rules, over or {})
    return rules


# ------------------------------------------------------------------ identity and evidence
def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def evidence_id(file_sha: str, key: str) -> str:
    """Stable ID for one measurement on one file: EV-<file sha8>-<metric>."""
    return f"EV-{file_sha[:8]}-{key}"


def failure(rule: str, check: str, message: str, *, slide=None, shape=None, sheet=None, cell=None, measured=None,
            limit=None, fix_scope: str = "content", severity: str = "error", status: str = "fail") -> dict:
    """One machine-readable failure. `message` is written so any LLM can act on it without other context."""
    f = {"rule": rule, "check": check, "status": status, "severity": severity, "fix_scope": fix_scope,
         "message": message}
    for k, v in (("slide", slide), ("shape", shape), ("sheet", sheet), ("cell", cell), ("measured", measured),
                 ("limit", limit)):
        if v is not None:
            f[k] = v
    return f


def summarize(failures: list[dict], rules_run: list[str]) -> dict:
    """Per-rule status: pass / fail / not_run (a rule that could not be evaluated is never reported as a pass)."""
    by = {r: "pass" for r in rules_run}
    for f in failures:
        r = f["rule"]
        if f["status"] == "fail" and f["severity"] == "error":
            by[r] = "fail"
        elif f["status"] == "not_run" and by.get(r) == "pass":
            by[r] = "not_run"
        elif f["status"] == "fail" and by.get(r) == "pass":
            by[r] = "warn"
    return by


# ------------------------------------------------------------------ LibreOffice
def find_soffice() -> str | None:
    """LibreOffice from the one resolver (meshpool_harness/office_runtime.py): MH_SOFFICE, the copy bundled in the
    app. A system install counts only for developers (MH_ALLOW_SYSTEM_SOFFICE=1)."""
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice()


FONT_SUBSTITUTES = {"Segoe UI": "Selawik", "Segoe UI Semibold": "Selawik"}

# Measuring and drawing use one face on every computer: Selawik, which has Segoe UI's metrics. A deck then fits (or
# does not) the same way on Windows, macOS and Linux. LibreOffice on Windows does not pick up the profile's own fonts
# folder (told to draw Segoe UI with Selawik it found no Selawik and fell back to DejaVu Sans, a much wider face), so the
# app installs the bundled Selawik for the Windows session first (AddFontResourceExW, no admin rights needed; removed
# again at exit), and LibreOffice, a separate process, finds it by name. Only when that fails does Windows use its own
# Segoe UI for both measuring and drawing, so the two still agree.
# family -> files for (regular, bold, italic, bold italic)
WINDOWS_FACES = {"segoe ui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
                 "segoe ui semibold": ("seguisb.ttf", "seguisb.ttf", "seguisbi.ttf", "seguisbi.ttf")}

_SELAWIK_SESSION: list = []      # the Selawik files installed for this Windows session (empty: none, or not Windows)
_SELAWIK_TRIED: list = []


def _remove_session_fonts() -> None:
    try:
        import ctypes
        for f in _SELAWIK_SESSION:
            ctypes.windll.gdi32.RemoveFontResourceExW(f, 0, 0)
    except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
        pass
    _SELAWIK_SESSION.clear()


def _install_selawik_for_session() -> bool:
    """Install the bundled Selawik for this Windows session so a LibreOffice started afterwards finds it. True when
    installed; False when not Windows or Windows refused (the caller then falls back to Segoe UI itself)."""
    if _SELAWIK_TRIED:
        return bool(_SELAWIK_SESSION)
    _SELAWIK_TRIED.append(True)
    try:
        import ctypes
        add = ctypes.windll.gdi32.AddFontResourceExW
        add.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
        for f in sorted((Path(__file__).resolve().parent / "fonts").glob("Selawik-*.ttf")):
            if add(str(f), 0, None) > 0:
                _SELAWIK_SESSION.append(str(f))
    except Exception:  # noqa: BLE001 - no Windows API here: nothing installed
        _SELAWIK_SESSION.clear()
    if _SELAWIK_SESSION:
        import atexit
        atexit.register(_remove_session_fonts)
    return bool(_SELAWIK_SESSION)


def _windows_font_dirs() -> list:
    dirs = [Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:\\Windows") / "Fonts"]
    if os.environ.get("LOCALAPPDATA"):
        dirs.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts")   # fonts installed per user
    return dirs


def _on_windows() -> bool:
    return os.name == "nt"


def windows_font_file(family: str, bold: bool = False, italic: bool = False) -> str | None:
    """The file of a font Windows itself carries (Segoe UI, Segoe UI Semibold), or None: not Windows, not installed, or
    the bundled Selawik is in use (the normal case, so measuring matches the other computers)."""
    if not _on_windows() or _install_selawik_for_session():
        return None
    files = WINDOWS_FACES.get((family or "").lower())
    if not files:
        return None
    for d in _windows_font_dirs():
        p = d / files[(1 if bold else 0) + (2 if italic else 0)]
        if p.is_file():
            return str(p)
    return None


# macOS (0.0.52, the owner's water cycle deck): LibreOffice there reads only the fonts installed on the Mac and its own
# folder, never the profile's, and no Mac has Segoe UI. Told to draw Segoe UI with Selawik it found neither: plain
# words came out in Arial and every bold one in Arial Black, a fifth wider than measured ("Undergroun / d", a rule
# shorter than its heading, a list pushed to the top of its boxes). Its own folder has Liberation Sans, so a deck in
# Segoe UI is measured and drawn with that on a Mac; meshpool's own decks are set in Arial there (template.py).
MAC_SUBSTITUTE = "Liberation Sans"


def _on_mac() -> bool:
    return sys.platform == "darwin"


def font_substitutes() -> dict:
    """FONT_SUBSTITUTES, less the faces drawn as themselves (Segoe UI on Windows when Selawik could not be installed)."""
    if _on_mac():
        return {a: MAC_SUBSTITUTE for a in FONT_SUBSTITUTES}
    return {a: b for a, b in FONT_SUBSTITUTES.items() if not windows_font_file(a)}


# Settings that keep a LibreOffice run in the background from ever putting something on the screen: no Java (the
# bundled LibreOffice has none, and asking for it makes macOS offer to install a JDK), no auto-save or recovery data
# (after a crash LibreOffice offers to recover it; their timers fire in the middle of a long conversion), no
# crash-report prompt on the next start, no update check. And what made headless runs fail (FAILURE_MODES_0032 L1, L7):
# - no ".~lock.<name>#" files (UseDocumentOOoLockFile): a run that died left its lock next to the file it was saving,
#   and the next run then aborted its own save ("SfxBaseModel::impl_store failed: Io Abort") and exited 0 with no
#   file. meshpool's conversions write to folders of their own, so the lock protects nothing there.
# - no OpenCL (UseOpenCL): Calc hands formula groups to the graphics driver, whose bugs end the whole run; every
#   fresh profile also runs LibreOffice's OpenCL self-test at its first start.
# - no Skia (UseSkia): Windows draws through the graphics driver with it, another driver in the path of a conversion.
QUIET_PROFILE = "".join(
    f'<item oor:path="{path}"><prop oor:name="{name}" oor:op="fuse"><value>{value}</value></prop></item>'
    for path, name, value in (
        ("/org.openoffice.Office.Java/VirtualMachine", "Enable", "false"),
        ("/org.openoffice.Office.Recovery/AutoSave", "Enabled", "false"),
        ("/org.openoffice.Office.Recovery/AutoSave", "UserAutoSaveEnabled", "false"),
        ("/org.openoffice.Office.Recovery/RecoveryInfo", "Enabled", "false"),
        ("/org.openoffice.Office.Common/Misc", "CrashReport", "false"),
        ("/org.openoffice.Office.Common/Misc", "UseDocumentSystemFileLocking", "false"),
        ("/org.openoffice.Office.Common/Misc", "UseDocumentOOoLockFile", "false"),
        ("/org.openoffice.Office.Common/Misc", "UseOpenCL", "false"),
        ("/org.openoffice.Office.Common/VCL", "UseSkia", "false"),
        ("/org.openoffice.Office.Jobs/Jobs/org.openoffice.Office.Jobs:Job['UpdateCheck']/Arguments",
         "AutoCheckEnabled", "false")))
QUIET_MARK = 'oor:name="UseDocumentOOoLockFile"'      # a profile that has this has every setting above


def quiet_profile(profile: Path) -> None:
    """Make sure a LibreOffice profile has the QUIET_PROFILE settings: a new folder gets the whole meshpool profile
    (_profile_fonts); one LibreOffice already set up (an agent's own --terminate_after_init profile, a kept one from an
    older meshpool) gets the settings added to what it has. Never raises."""
    xcu = Path(profile) / "user" / "registrymodifications.xcu"
    try:
        if not xcu.is_file():
            _profile_fonts(Path(profile))
            return
        text = xcu.read_text(encoding="utf-8", errors="replace")
        if QUIET_MARK in text or "</oor:items>" not in text:
            return
        xcu.write_text(text.replace("</oor:items>", QUIET_PROFILE + "</oor:items>", 1), encoding="utf-8")
    except OSError:
        pass


def _profile_fonts(profile: Path) -> None:
    """The throwaway profile carries the bundled fonts and a substitution table, so LibreOffice draws Segoe UI with
    Selawik (same metrics) on every computer. Without it a machine lacking Segoe UI falls back to a wider face and
    the render check reports overflows that PowerPoint never shows."""
    try:
        here = Path(__file__).resolve().parent / "fonts"
        fonts = profile / "user" / "fonts"
        fonts.mkdir(parents=True, exist_ok=True)
        for f in here.glob("*.ttf"):
            shutil.copy2(f, fonts / f.name)
        pairs = "".join(
            f'<item oor:path="/org.openoffice.Office.Common/Font/Substitution/FontPairs"><node oor:name="_{i}" '
            f'oor:op="replace"><prop oor:name="Always" oor:op="fuse"><value>true</value></prop>'
            f'<prop oor:name="OnScreenOnly" oor:op="fuse"><value>false</value></prop>'
            f'<prop oor:name="ReplaceFont" oor:op="fuse"><value>{a}</value></prop>'
            f'<prop oor:name="SubstituteFont" oor:op="fuse"><value>{b}</value></prop></node></item>'
            for i, (a, b) in enumerate(font_substitutes().items()))
        (profile / "user" / "registrymodifications.xcu").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry" '
            'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<item oor:path="/org.openoffice.Office.Common/Font/Substitution"><prop oor:name="Replacement" '
            'oor:op="fuse"><value>true</value></prop></item>' + pairs +
            # recalculate every formula on load: by default LibreOffice keeps the values cached in an xlsx, so a
            # workbook whose inputs were edited elsewhere was checked against stale results (0 = always)
            '<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" '
            'oor:op="fuse"><value>0</value></prop></item>'
            '<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" '
            'oor:op="fuse"><value>0</value></prop></item>' + QUIET_PROFILE + '</oor:items>', encoding="utf-8")
    except OSError:                                        # the conversion still runs, with the system's fonts
        pass


_LIVE: set = set()          # LibreOffice runs in flight (P-04: killed with their whole process tree on timeout and at exit)


def _kill_tree(proc) -> None:
    import signal
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def kill_all_soffice() -> None:
    """Stop every LibreOffice run this process started, with everything it started, and the kept one."""
    for pr in list(_LIVE):
        _kill_tree(pr)
    try:
        from meshpool_harness import lo_run, lo_session
        lo_run.kill_live()
        lo_session.kill_all()
    except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
        pass


import atexit as _atexit
_atexit.register(kill_all_soffice)


def _run_tree(cmd: list, timeout: int):
    """subprocess.run(capture_output, text) that runs the command in its own process group (a job on Windows) and kills
    the whole tree when the timeout passes: soffice starts a second process that plain kill() leaves running. Watched
    (lo_run.watched_run): it also dies with this process, and kill_all_soffice ends it."""
    from meshpool_harness import lo_run
    return lo_run.watched_run(cmd, timeout=timeout, capture_output=True, text=True)


# ------------------------------------------------------------------ conversion cache
# One deck build renders the same .pptx to PDF for the validator and again for the reviewers' page images; a workbook
# is recalculated by QA, by the workbook rules and again for the review digest. Each run is a fresh LibreOffice with a
# new profile (one to two CPU seconds). A conversion is kept for CONVERT_TTL_S, keyed by the source's bytes (sha256),
# its name, the target format, the kind of run and the soffice executable (path, mtime, size): the same input gives
# the same file back without starting LibreOffice. Callers always get their own copy. MH_CONVERT_CACHE=0 turns it off.
CONVERT_TTL_S = 600
CONVERT_KEEP = 24


def _convert_dir() -> Path:
    from meshpool_harness import config as C
    return C.home() / "cache" / "soffice"


def convert_key(src: str, to: str, exe: str, kind: str) -> str | None:
    if os.environ.get("MH_CONVERT_CACHE", "1") == "0":
        return None
    try:
        h = hashlib.sha256()
        with open(src, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        st = os.stat(exe)
        sig = repr((h.hexdigest(), Path(src).name, to, kind, os.path.realpath(exe), st.st_mtime_ns, st.st_size))
    except OSError:
        return None
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:40]


def replace_file(tmp, out, same: bool = True) -> None:
    """os.replace(tmp, out) for a file several builds may write at once. Windows refuses ("access denied") while
    another build is replacing or reading the same file. same=True (a cache keyed by its content): the bytes are the
    same either way, so once the other copy is in place, take that. same=False (a file the user gets): keep trying,
    and raise if it stays locked, so an older copy is never passed off as the new one."""
    for i in range(6):
        try:
            os.replace(tmp, out)
            return
        except PermissionError:
            if same and i >= 1 and Path(out).exists():
                Path(tmp).unlink(missing_ok=True)
                return
            time.sleep(0.05 * (i + 1))
    os.replace(tmp, out)


def convert_cached(key: str | None, dest: Path) -> bool:
    """Copy a kept conversion to dest. False when there is none (or it is older than CONVERT_TTL_S)."""
    if not key:
        return False
    f = _convert_dir() / key
    try:
        if time.time() - f.stat().st_mtime > CONVERT_TTL_S:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + f".{os.getpid()}.part")
        shutil.copyfile(f, tmp)
        replace_file(tmp, dest, same=False)
    except OSError:
        return False
    return True


def convert_keep(key: str | None, made: Path) -> None:
    """Keep a finished conversion (written whole, then moved in) and drop the oldest past CONVERT_KEEP."""
    if not key:
        return
    try:
        d = _convert_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{key}.{os.getpid()}.part"
        shutil.copyfile(made, tmp)
        replace_file(tmp, d / key)
        kept = sorted((f for f in d.iterdir() if not f.name.endswith(".part")), key=lambda f: f.stat().st_mtime)
        old = time.time() - CONVERT_TTL_S
        for f in kept[:-CONVERT_KEEP] + [f for f in kept[-CONVERT_KEEP:] if f.stat().st_mtime < old]:
            f.unlink(missing_ok=True)                    # past the limit, or expired: nothing stays longer than needed
    except OSError:
        pass


class _ProfileSlots:
    """Throwaway LibreOffice profiles owned by this process, handed out one run at a time and kept for the next run.
    A run that fails or times out gives its profile up (it is deleted), so a half-written one is never reused. Two runs
    at once get two profiles (LibreOffice locks a profile), at most MAX kept; more runs than that use a new one each."""
    MAX = 3

    def __init__(self):
        self._free: list[str] = []
        self._lock = threading.Lock()
        self._made = 0
        self._root: str | None = None

    def _dir(self) -> str:
        if self._root is None:
            self._root = tempfile.mkdtemp(prefix="meshpool-lo-slots-")
            _atexit.register(shutil.rmtree, self._root, True)
        return self._root

    @contextlib.contextmanager
    def __call__(self):
        with self._lock:
            prof = self._free.pop() if self._free else None
            if prof is None and self._made < self.MAX:
                self._made += 1
                prof = os.path.join(self._dir(), f"slot-{self._made}-{self._made_total()}")
        if prof is None:                                   # every slot is busy: a one-off profile, as before
            with tempfile.TemporaryDirectory() as one:
                _profile_fonts(Path(one))
                yield one
            return
        if not Path(prof).exists():
            _profile_fonts(Path(prof))
        try:
            yield prof
        except BaseException:                              # a run that raised (timeout...) may have left it half written
            self.discard(prof)
            raise
        finally:
            with self._lock:
                if Path(prof).exists():
                    self._free.append(prof)
                else:
                    self._made -= 1

    def _made_total(self) -> int:
        self._n = getattr(self, "_n", 0) + 1
        return self._n

    def discard(self, prof) -> None:
        shutil.rmtree(prof, ignore_errors=True)


profile_slot = _ProfileSlots()


def soffice_convert(src: str, to: str, out_dir: str, timeout: int = 240) -> Path:
    """Headless convert. The same input converted again within CONVERT_TTL_S comes from the conversion cache (see
    above); anything else goes to the kept LibreOffice (meshpool_harness.lo_session), and only when that is not
    available to a one-off run with a throwaway profile, so parallel runs never share a lock."""
    from meshpool_harness import office_runtime
    exe = find_soffice()
    if not exe:
        raise office_runtime.Unavailable()
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    ext = to.split(":")[0]
    out = Path(out_dir) / (Path(src).stem + "." + ext)
    key = convert_key(src, to, exe, "forge-fonts")           # read before the run: out may be src itself
    if convert_cached(key, out):
        return out
    from meshpool_harness import lo_session                  # the kept LibreOffice: no new process per conversion
    t_all = time.time()
    made = lo_session.convert(exe, src, to, out_dir, timeout)
    if made is not None and made.exists():
        convert_keep(key, made)
        return made
    t0 = time.time()
    # A profile that is made once and reused (profile_slot) instead of a new one per run: a new profile means copying
    # the bundled fonts and letting LibreOffice build its settings and font list again, hundreds of new files that
    # antivirus scans on a business laptop, for every one of the dozens of checks a deck goes through.
    with profile_slot() as profile:
        # the clean environment (no PYTHONHOME of the app's own Python), its own process group, a slow first start
        # tried once more (lo_run.run_soffice)
        from meshpool_harness import lo_run
        r = lo_run.run_soffice([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--norestore",
                                "--nologo", "--nodefault", "--convert-to", to, "--outdir", str(out_dir), str(src)],
                               max(min(60, int(timeout)), int(timeout - (time.time() - t_all))))   # the caller's deadline; 60 s at least only where it allows that much
        if (r.returncode != 0 and not out.exists()) or getattr(r, "crashed_once", False):
            profile_slot.discard(profile)                  # a run that failed or crashed may have left it half written
    if not out.exists():
        raise RuntimeError(f"LibreOffice could not convert {Path(src).name}: "
                           f"{lo_run.failure_reason(r.returncode, r.stderr or r.stdout, exe)}")
    if r.returncode == 0 and out.stat().st_mtime >= t0 - 2:   # this run wrote it (not a file left from before)
        convert_keep(key, out)
    return out


# ------------------------------------------------------------------ fonts
# Open fonts bundled in engines/forge/fonts (SIL OFL): Selawik has Segoe UI's metrics, so slides set in Segoe UI are
# measured exactly before they are drawn.
BUNDLED = {"selawik": ("Selawik-Regular.ttf", "Selawik-Bold.ttf")}


@lru_cache(maxsize=64)
def font_file(family: str, bold: bool = False, italic: bool = False, metric_map: tuple = ()) -> tuple[str | None, bool]:
    """Returns (path, exact). exact is False when a metric-compatible substitute or a fallback was used."""
    mapping = dict(metric_map)
    style = ("Bold" if bold else "") + ("Italic" if italic else "")
    if _on_mac() and family in FONT_SUBSTITUTES:         # measured as the face LibreOffice draws it with on a Mac
        family = MAC_SUBSTITUTE
    # fonts shipped with the engine come first: measuring is then exact on every computer (fc-match is Linux-only)
    # ...and a face LibreOffice is told to draw with a bundled one (FONT_SUBSTITUTES: Segoe UI as Selawik) is measured
    # as that face whatever map the caller passed: measure_pptx's rules map has no Segoe UI, so since the substitute
    # rule below it was measured as whatever fc-match names (Inter on one machine), and fitted text "overflowed"
    real = windows_font_file(family, bold, italic)       # Windows only when Selawik could not be installed for LibreOffice
    if real:
        return real, True
    for name in (family, mapping.get(family), FONT_SUBSTITUTES.get(family)):
        own = BUNDLED.get((name or "").lower())
        if own and not italic:
            path = Path(__file__).with_name("fonts") / own[1 if bold else 0]
            if path.exists():
                return str(path), name == family
    # ...then the faces in the LibreOffice that ships in the app, the files it draws with (Carlito for Calibri,
    # Liberation for Arial and Times New Roman, Caladea for Cambria). fc-match is not on macOS or Windows and the
    # /usr/share fallback below is a Debian path, so there every deck in those faces was measured at a guessed width.
    for name, exact in ((family, True), (mapping.get(family), False)):
        own = (_windows_office_face(name, bold, italic) or _bundled_office_font(name, style)) if name else None
        if own:
            return own, exact
    subst = None
    for name, exact in ((family, True), (mapping.get(family), False)):
        if not name:
            continue
        fc = shutil.which("fc-match")
        if fc:
            try:
                q = f"{name}:style={style or 'Regular'}"
                r = subprocess.run([fc, "-f", "%{family}\t%{file}", q], capture_output=True, text=True, timeout=10)
                fam, _, path = r.stdout.partition("\t")
                if path and name.lower() in fam.lower():
                    if bold and "bold" not in path.lower() and _is_variable(path):
                        path += "|Bold"
                    return path, exact
                if path and name == family and Path(path).is_file() and not _is_variable(path):
                    subst = path              # the face this computer (and LibreOffice on it) sets in its place
            except Exception:  # noqa: S110 - best-effort, safe to skip
                pass
    if subst:                                 # Georgia without Georgia or Gelasio: measured as the substitute that is
        return subst, False                   # drawn (DejaVu Serif), not as narrow Carlito: titles overran (P1)
    fallback = "/usr/share/fonts/truetype/crosextra/Carlito-" + ({"": "Regular"}.get(style, style)) + ".ttf"
    if Path(fallback).exists():
        return fallback, False
    return None, False


# Where the LibreOffice in the app keeps its fonts (packaging/lo_prune.py keeps Liberation, Carlito, Caladea, DejaVu
# and Noto): share/fonts/truetype on Windows and Linux, inside the app bundle on macOS.
OFFICE_FONT_DIRS = ("share/fonts/truetype", "LibreOffice.app/Contents/Resources/fonts/truetype", "Resources/fonts/truetype")

# The Office faces Windows itself carries, which LibreOffice on Windows draws with (regular, bold, italic, bold italic).
WINDOWS_OFFICE_FACES = {"calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
                        "arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
                        "times new roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
                        "georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"),
                        "cambria": ("cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf")}


def _windows_office_face(name: str, bold: bool, italic: bool) -> str | None:
    """On Windows, the system file of an Office face (Calibri, Arial...), or None. LibreOffice draws with these there,
    and without them a deck in Calibri on Windows had no file at all: its titles were measured at a guessed width."""
    if not _on_windows():
        return None
    files = WINDOWS_OFFICE_FACES.get((name or "").lower())
    if not files:
        return None
    for d in _windows_font_dirs():
        p = d / files[(1 if bold else 0) + (2 if italic else 0)]
        if p.is_file():
            return str(p)
    return None


def _office_roots() -> list:
    """The app's LibreOffice, then the one in use (MH_SOFFICE or a system install): <root>/program/soffice."""
    roots = []
    try:
        from meshpool_harness import office_runtime
        roots.append(office_runtime.bundled_dir())
        exe = office_runtime.find_soffice()
        if exe:
            roots.append(Path(exe).resolve().parent.parent)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "engines.forge.common._office_roots")
    return roots


def _bundled_office_font(name: str, style: str) -> str | None:
    """<the app's LibreOffice>/.../fonts/truetype/<Name without spaces>-<Style>.ttf ("Liberation Sans", "Bold" ->
    LiberationSans-Bold.ttf), or None when the app carries no such file (a source checkout carries none)."""
    fname = f"{name.replace(' ', '')}-{style or 'Regular'}.ttf"
    for base in _office_roots():
        for d in OFFICE_FONT_DIRS:
            p = base / d / fname
            if p.is_file():
                return str(p)
    return None


@lru_cache(maxsize=64)
def _is_variable(path: str) -> bool:
    try:
        from PIL import ImageFont
        return bool(ImageFont.truetype(path, 10).get_variation_names())
    except Exception:
        return False


@lru_cache(maxsize=512)
def _pil_font(path: str, size_pt: float):
    """`path` may carry '|Bold' (or another named instance) for variable fonts such as Gelasio."""
    from PIL import ImageFont
    path, _, inst = path.partition("|")
    f = ImageFont.truetype(path, max(1, int(round(size_pt * 10))))
    if inst:
        try:
            f.set_variation_by_name(inst)
        except Exception as _swx:
            swallowed(_swx, "forge.common._pil_font")
    return f


ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
ARABIC_FONT = {False: str(Path(__file__).parent / "fonts" / "NotoSansArabic-Regular.ttf"),
               True: str(Path(__file__).parent / "fonts" / "NotoSansArabic-Bold.ttf")}


# the words the engine writes itself, on an Arabic slide ("Next step | What it involves" stood over an Arabic table, 24 Dec 2026)
AR_WORDS = {"Next step": "الخطوة التالية", "What it involves": "ما تتضمنه", "Owner and timing": "المسؤول والموعد", "Owner": "المسؤول",
            "Timing": "الموعد", "Action": "الإجراء", "Agenda": "جدول الأعمال"}


def is_rtl(text: str, share: float = 0.3) -> bool:
    """Is this text mostly Arabic script (letters only counted)?"""
    letters = [c for c in text or "" if c.isalpha()]
    return bool(letters) and sum(bool(ARABIC.match(c)) for c in letters) / len(letters) >= share


LTR = "\u200e"                                             # keeps the order of what stands between two of them in a line that reads right to left


def in_order(parts: list[str]) -> list[str]:
    """The runs of a line with each amount and signed number in such marks: "$m" in an Arabic line is drawn "m$" without them, "+8" as "8+"."""
    line, marks, at = "".join(parts), [], 0
    for w in [] if LTR in line else line.split(" "):       # whoever wrote one said which part it is
        core = w.strip("()[]«».,،؛:!?؟\"'")
        signed = core[:1] in ("+", "-", "−") and core[1:2].isdigit() or any(unicodedata.category(c) == "Sc" for c in core) and any(c.isascii() and c.isalnum() for c in core)
        if signed and not ARABIC.search(core):
            marks += [at + w.index(core), at + w.index(core) + len(core)]
        at += len(w) + 1
    out, start = [], 0
    for t in parts:
        for k in reversed([m - start for m in marks if start <= m < start + len(t) or m == len(line) == start + len(t)]):
            t = t[:k] + LTR + t[k:]
        out.append(t)
        start += len(out[-1].replace(LTR, "")) if marks else len(t)
    return out


@lru_cache(maxsize=64)
def _arabic_font(bold: bool, size_pt: float):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(ARABIC_FONT[bold], max(1, int(round(size_pt * 10))), layout_engine=ImageFont.Layout.RAQM)
    except Exception:  # noqa: BLE001 - no raqm: basic layout still gives the advance widths
        return ImageFont.truetype(ARABIC_FONT[bold], max(1, int(round(size_pt * 10))))


@lru_cache(maxsize=262144)
def text_width_in(text: str, size_pt: float, path: str | None) -> float:
    """Width in inches of one line of text. The answer depends only on the text, the size and the font file path
    (the file itself is chosen by the caller, so a different font file on another computer is a different key), so
    it is remembered: the check and the renderer ask for the same few thousand strings again and again."""
    if text and ARABIC.search(text):                 # Arabic is measured shaped (joined letters), right to left, with
        bold = bool(path) and "bold" in path.lower()  # the bundled Noto Sans Arabic: Latin fonts have no Arabic glyphs
        f = _arabic_font(bold, size_pt)
        try:
            return f.getlength(text, direction="rtl") / 10 / 72
        except Exception:  # noqa: BLE001
            return f.getlength(text) / 10 / 72
    if not path:
        return len(text) * size_pt * 0.5 / 72          # crude average advance when no font file exists at all
    return _pil_font(path, size_pt).getlength(text) / 10 / 72


@lru_cache(maxsize=65536)
def wrap_lines(text: str, width_in: float, size_pt: float, path: str | None, safety: float = 0.95) -> int:
    usable = max(width_in * safety, 0.05)
    n = 0
    for para in text.split("\n"):
        cur = ""
        lines = 1
        for word in para.split():
            trial = f"{cur} {word}".strip()
            if not cur or text_width_in(trial, size_pt, path) <= usable:
                cur = trial
            else:
                lines += 1
                cur = word
        n += lines
    return n


# ------------------------------------------------------------------ PowerPoint templates
_MAIN_TYPES = (b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
               b"application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
               b"application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml")


def open_pptx(path):
    """python-pptx Presentation for a .pptx, or a .potx / .pptm / .potm, which python-pptx refuses by the content
    type of the main part: those are opened from an in-memory copy with the type rewritten to a presentation's."""
    import io
    import zipfile
    from pptx import Presentation
    with zipfile.ZipFile(path) as zin:
        ct = zin.read("[Content_Types].xml")
        if not any(t in ct for t in _MAIN_TYPES):
            return Presentation(path)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    for t in _MAIN_TYPES:
                        data = data.replace(t, b"application/vnd.openxmlformats-officedocument.presentationml."
                                               b"presentation.main+xml")
                zout.writestr(item, data)
    buf.seek(0)
    return Presentation(buf)


# ------------------------------------------------------------------ numbers
# One extractor for every number check, and it reads a figure as the figure book does (engines/sheets/said.py). The renderer records
# numbers with it (provenance) and P13 / P14 and the
# pre-render fact check read numbers with it, so what was recorded is exactly what is checked.
# A comma groups thousands only before three digits: "40,46,52,60,70" is five figures (p3 battery: the user's own
# series read as 4,046,526,070, so every figure on the chart slide was called illustrative), "1,200,000" is one.
NUM = re.compile(r"(?<![\w.])[-+]?\$?\(?(?:\d{1,3}(?:,\d{3})+(?![\d])|\d+)(?:\.\d+)?\)?\s?(?:%|pp|x|bn|b|m|mm|k|million|billion|thousand)?(?![\w])", re.I)


_RANGE_TAIL = re.compile(r"\s*(?:-|\u2013|to)\s*\$?\d[\d,]*(?:\.\d+)?\s?(%|pp|x|bn|mm|million|billion|thousand)(?![\w])", re.I)


def _read(text: str, plain: list[tuple], ignore) -> list[tuple]:
    """The figures with those the figure book reads in another way than NUM: "72 000 \u20ac" is one figure, "8,5 %" too, "3,2 milliards" has a scale.
    NUM keeps what that reader leaves out on purpose (a bare year, the 3 of "page 3")."""
    from engines.sheets import said as S
    names = {1e3: "k", 1e6: "m", 1e9: "bn"}
    for s in S.mentions(text):
        old = [x for x in plain if x[0] < s.end and s.start < x[1]]
        unit = {"%": "%", "x": "x"}.get(s.kind, names.get(s.scale, ""))
        if len(old) == 1 and abs(old[0][3]) == s.n and (not unit or SCALE.get(old[0][4]) == SCALE.get(unit)):
            continue
        if re.match(r",\d", text[s.end:]) and "," in s.text:                # "40,46,52": figures of a list, no decimals
            continue
        plain = [x for x in plain if x not in old]
        if unit or s.cur or ignore is None or not ignore.match(f"{s.n:.{s.places}f}"):
            plain.append((s.start, s.end, s.text.strip(), -s.n if s.neg else s.n, unit))
    return sorted(plain)


@functools.lru_cache(maxsize=8192)
def _numbers(text: str, ignore) -> tuple:
    """(raw, value, unit) for every number in text; years and small ordinals filtered by `ignore`."""
    out = []
    for m in NUM.finditer(text):
        raw = m.group(0).strip()
        core = re.sub(r"[^\d.]", "", raw.split()[0] if " " in raw else raw)
        if not core or core == ".":
            continue
        shared = None                                   # a range's first figure takes its unit: "81-83%" is 81% and
        if not re.search(r"(%|pp|x|bn|b|mm|m|k|million|billion|thousand)\s*\)?$", raw, re.I):   # 83%, not a bare 81
            r_ = _RANGE_TAIL.match(text, m.end())
            if r_:
                shared = r_.group(1)
        if ignore is not None and ignore.match(core) and not shared and "," not in raw and \
                not re.search(r"%|\$|bn|b$|m$|k$|x$|million|billion|thousand", raw, re.I):
            continue
        try:
            v = float(core)
        except ValueError:
            continue
        if raw.startswith("-") or (raw.startswith("(") and ")" in raw):   # (7.1) is a negative; "(7.1%" is an aside
            v = -v
        unit = (re.search(r"(%|pp|x|bn|b|mm|m|k|million|billion|thousand)\s*$", raw, re.I) or [None])[0]
        unit = unit.lower() if unit else (shared or "")
        out.append((m.start(), m.end(), raw, v, unit))
    return tuple(x[2:] for x in _read(text, out, ignore))


def numbers(text: str, ignore: re.Pattern | None = None) -> list[tuple[str, float, str]]:
    """(raw, value, unit) for every number in text; years and small ordinals filtered by `ignore`."""
    return list(_numbers(text, ignore))


SCALE = {"": 1, "k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}


def candidates(v: float, unit: str) -> list[float]:
    """A quoted number may be stated in the chart's own units or scaled: compare against all plausible readings."""
    if unit in ("%", "pp"):
        return [v, v / 100]
    s = SCALE.get(unit, 1)
    return sorted({v, v * s, v * s / 1e3, v * s / 1e6, v * s / 1e9})


_LABEL_YEAR = re.compile(r"(?i)^\s*(?:(?:fy|cy)\s?'?(\d\d)|(?:fy|cy)?\s?((?:19|20)\d\d))\s?[aefpb]?(?:\s+(?!h[12]\b|q[1-4]\b)[a-z]+)?\s*$")
_GOAL = re.compile(r"(?i)\b(target|goal|aim|ambition)\b")


def label_year(label) -> int | None:
    """The year a chart label names (2024, FY24, FY2024E, "2030 target"); None for a quarter, a half or a name."""
    m = _LABEL_YEAR.match(str(label))
    return None if not m else int(m.group(2)) if m.group(2) else 2000 + int(m.group(1)) if int(m.group(1)) < 70 else 1900 + int(m.group(1))


def rate_years(cats, vals) -> int | None:
    """The years a growth rate nobody asked for may run over: read from the first and the last label, never counted from
    the bars (80 in 1980 to 178 in 2024 was "+30.5%"). None, so no rate, when a year cannot be read, for less than two
    years, up to a target, and when the peak or the low is in between (21, 27, 16 is no steady fall)."""
    if len(cats) < 3 or len(vals) != len(cats) or _GOAL.search(str(cats[-1])):
        return None
    a, b = label_year(cats[0]), label_year(cats[-1])
    got = [v for v in vals if isinstance(v, (int, float))]
    if a is None or b is None or b - a < 2 or len(got) != len(vals) or got[0] <= 0 or got[-1] <= 0:
        return None
    lo, hi = min(got[0], got[-1]), max(got[0], got[-1])
    return None if any(v > hi * 1.1 or v < lo * 0.9 for v in got[1:-1]) else b - a
