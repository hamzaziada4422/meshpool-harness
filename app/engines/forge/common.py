"""Shared pieces for the forge measurers and validators: rule config, failure records, evidence IDs, LibreOffice,
font metrics. Nothing here calls a model."""
from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import yaml
from meshpool_harness.core.swallowed import swallowed

HERE = Path(__file__).resolve().parent
EMU_PER_IN = 914400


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


def font_substitutes() -> dict:
    """FONT_SUBSTITUTES, less the faces drawn as themselves (Segoe UI on Windows when Selawik could not be installed)."""
    return {a: b for a, b in FONT_SUBSTITUTES.items() if not windows_font_file(a)}


def _profile_fonts(profile: Path) -> None:
    """The fonts and settings of a LibreOffice profile (meshpool_harness/office_runtime/profile.py owns them)."""
    from meshpool_harness.office_runtime import profile as P
    P.write_files(Path(profile))


def _kill_tree(proc) -> None:
    from meshpool_harness.office_runtime import proc as R
    R.kill_tree(proc)


def kill_all_soffice() -> None:
    """Stop every LibreOffice this process runs (one-off runs in flight and its own engine), with everything they
    started. The shared broker is left alone: other processes use it (office_runtime.stop_broker ends it)."""
    try:
        from meshpool_harness import office_runtime
        from meshpool_harness.office_runtime import proc as R, session as S
        R.kill_live()
        S.kill_all()
        office_runtime.shutdown()
    except Exception:  # noqa: BLE001, S110 - best-effort, safe to skip
        pass


def replace_file(tmp, out, same: bool = True) -> None:
    """os.replace(tmp, out) for a file several builds may write at once. Windows refuses ("access denied") while
    another build is replacing or reading the same file. same=True (a file keyed by its content): the bytes are the
    same either way, so once the other copy is in place, take that. same=False (a file the user gets): keep trying,
    and raise if it stays locked, so an older copy is never passed off as the new one."""
    import time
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


def soffice_convert(src: str, to: str, out_dir: str, timeout: int = 240) -> Path:
    """Headless convert, through the one LibreOffice (meshpool_harness.office_runtime): its queue, its cache keyed by
    content, its pre-started profile with the bundled fonts. Raises office_runtime.Unavailable without a LibreOffice
    and RuntimeError with the reason when the conversion failed."""
    from meshpool_harness import office_runtime
    try:
        return office_runtime.convert(src, to, out_dir, timeout=timeout)
    except office_runtime.ConvertFailed as e:
        raise RuntimeError(str(e)) from None


# ------------------------------------------------------------------ fonts
# Open fonts bundled in engines/forge/fonts (SIL OFL): Selawik has Segoe UI's metrics, so slides set in Segoe UI are
# measured exactly before they are drawn.
BUNDLED = {"selawik": ("Selawik-Regular.ttf", "Selawik-Bold.ttf")}


@lru_cache(maxsize=64)
def font_file(family: str, bold: bool = False, italic: bool = False, metric_map: tuple = ()) -> tuple[str | None, bool]:
    """Returns (path, exact). exact is False when a metric-compatible substitute or a fallback was used."""
    mapping = dict(metric_map)
    style = ("Bold" if bold else "") + ("Italic" if italic else "")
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
    except Exception:  # noqa: BLE001
        pass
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


def is_rtl(text: str, share: float = 0.3) -> bool:
    """Is this text mostly Arabic script (letters only counted)?"""
    letters = [c for c in text or "" if c.isalpha()]
    return bool(letters) and sum(bool(ARABIC.match(c)) for c in letters) / len(letters) >= share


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


def positive_axis_ids(chart):
    """python-pptx's chart templates use negative axis ids; the schema says unsignedInt. Map them to positive ids."""
    C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    cs = chart._chartSpace
    seen = {}
    for el in cs.iter(f"{C}axId", f"{C}crossAx"):
        v = el.get("val")
        if v and v.startswith("-"):
            el.set("val", seen.setdefault(v, str(50000 + 1000 * len(seen) + abs(int(v)) % 1000)))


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
# One extractor for every number check: the renderer records numbers with it (provenance) and P13 / P14 and the
# pre-render fact check read numbers with it, so what was recorded is exactly what is checked.
# A comma groups thousands only before three digits: "40,46,52,60,70" is five figures (p3 battery: the user's own
# series read as 4,046,526,070, so every figure on the chart slide was called illustrative), "1,200,000" is one.
NUM = re.compile(r"(?<![\w.])[-+]?\$?\(?(?:\d{1,3}(?:,\d{3})+(?![\d])|\d+)(?:\.\d+)?\)?\s?(?:%|pp|x|bn|b|m|mm|k|million|billion|thousand)?(?![\w])", re.I)


_RANGE_TAIL = re.compile(r"\s*(?:-|\u2013|to)\s*\$?\d[\d,]*(?:\.\d+)?\s?(%|pp|x|bn|mm|million|billion|thousand)(?![\w])", re.I)


def numbers(text: str, ignore: re.Pattern | None = None) -> list[tuple[str, float, str]]:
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
        if ignore is not None and ignore.match(core) and not shared and \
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
        out.append((raw, v, unit))
    return out


SCALE = {"": 1, "k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}


def candidates(v: float, unit: str) -> list[float]:
    """A quoted number may be stated in the chart's own units or scaled: compare against all plausible readings."""
    if unit in ("%", "pp"):
        return [v, v / 100]
    s = SCALE.get(unit, 1)
    return sorted({v, v * s, v * s / 1e3, v * s / 1e6, v * s / 1e9})
