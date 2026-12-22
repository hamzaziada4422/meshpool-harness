"""The slide library in the app: Settings, Slide library (GET/POST /api/slide-library) and `meshpool library`.

meshpool comes with a built-in slide library (read-only, in the app; shown in Settings with its count). A user adds a folder or a .zip of their own templates, icons and chart files; the import runs in the background
(one at a time) with progress, and adds only files it has not seen (engines/forge/library.py does the work). The
library is a folder in the user's data folder (config.home()/slide-library), never inside the app: every deck
meshpool builds from then on uses it (engines/forge/library_pick.py, library.style_chart, the library icons).
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

LOCK = threading.Lock()
JOB: dict = {"state": "idle"}
_CANCEL = threading.Event()
_THREAD: list = [None]


def _lib():
    from engines.forge import library as LIB
    return LIB


def _app_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def _check_location() -> None:
    """The library is never written inside the app (a bundle or a checkout's code folder)."""
    r = _lib().root().resolve()
    app = _app_dir()
    if r == app or app in r.parents:
        raise ValueError("The slide library cannot be inside the app's folder. Set MESHPOOL_KB to another folder.")


def view() -> dict:
    """What Settings shows: the library's counts and place, and the import in progress or the last one."""
    try:
        from meshpool_harness.ui import desktop as DK
        picker = DK.has_folder_picker()
    except Exception:                                      # noqa: BLE001
        picker = False
    with LOCK:
        job = dict(JOB)
    try:
        from meshpool_harness import library_asset as LA
        asset = LA.status()
    except Exception:                                      # noqa: BLE001
        asset = {"state": "off"}
    try:
        from engines.forge import library_online as LO
        online = LO.status()
        if online.get("error"):                            # saved as the exception's own words
            from meshpool_harness.errors import why
            online["error"] = why(online["error"])
    except Exception:                                      # noqa: BLE001
        online = {"on": False}
    return {"library": _lib().counts(), "job": job, "picker": picker, "sources": _lib().sources(), "asset": asset,
            "online": online}


ALLOWED_EXT = (".pptx", ".potx", ".zip", ".svg", ".png", ".emf", ".json")


def staging_dir() -> Path:
    """Where files chosen or dropped in the browser wait until they are imported (in the user's data folder)."""
    from meshpool_harness import config as C
    return C.home() / "slide-library-staging"


def stage(batch: str, name: str, data: bytes) -> dict:
    """Keep one chosen file in a staging folder for this batch; {"folder", "name", "size"}. The page then asks to add the
    folder, which is the same import as a folder the user typed. Old batches are cleared."""
    import re
    import shutil
    base = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]                 # no folder part, from any system
    safe = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", base).strip(" .") or "file"   # keeps letters of every language
    if Path(safe).suffix.lower() not in ALLOWED_EXT:
        raise ValueError(f"{safe} is not a kind of file the slide library uses. Choose .pptx, .potx, .zip, .svg or .png files.")
    b = re.sub(r"[^A-Za-z0-9]", "", str(batch or ""))[:24] or "batch"
    root = staging_dir()
    root.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for d in root.iterdir():                               # leftovers of earlier batches
        try:
            if d.is_dir() and d.name != b and now - d.stat().st_mtime > 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
    d = root / b
    d.mkdir(parents=True, exist_ok=True)
    p = d / safe
    if p.exists() and p.read_bytes() != data:                # another file with the same name in this batch: never overwrite it
        import hashlib
        tag = hashlib.sha256(data).hexdigest()[:8]
        p = d / f"{p.stem}-{tag}{p.suffix}"
        safe = p.name
    p.write_bytes(data)
    return {"folder": str(d), "name": safe, "size": len(data)}


def _run(path: str) -> None:
    def prog(frac, words):
        with LOCK:
            JOB.update(fraction=round(float(frac), 3), words=words)
    try:
        res = _lib().import_path(path, progress=prog, cancel=_CANCEL.is_set)
        with LOCK:
            JOB.update(state="cancelled" if res.get("cancelled") else "done", fraction=1.0, result=res,
                       words="Stopped" if res.get("cancelled") else "Done", finished=time.time())
    except Exception as e:                                 # noqa: BLE001 - shown in Settings, never a crash
        from meshpool_harness.errors import friendly_error, plain
        with LOCK:
            JOB.update(state="failed", error=friendly_error(plain(e))[0], finished=time.time())
    finally:
        try:                                               # files the page staged are in the library now
            p = Path(path).resolve()
            if staging_dir().resolve() in p.parents:
                import shutil
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


def start(path: str) -> dict:
    """Start importing a folder or a .zip in the background. ValueError when it cannot start."""
    p = Path(str(path or "").strip().strip('"')).expanduser()
    if not str(path or "").strip():
        raise ValueError("Choose a folder or a .zip file to add.")
    if not p.exists():
        raise ValueError("That file or folder does not exist.")
    if p.is_file() and p.suffix.lower() not in (".zip", ".pptx", ".potx", ".svg", ".png", ".emf", ".json"):
        raise ValueError("Add a folder or a .zip of .pptx, .potx, .svg, .png, .emf or .json files.")
    _check_location()
    r = _lib().root().resolve()
    if p.resolve() == r or r in p.resolve().parents:
        raise ValueError("That folder is the slide library itself.")
    with LOCK:
        if JOB.get("state") == "running":
            raise ValueError("An import is already running. Wait for it to finish or stop it.")
        _CANCEL.clear()
        JOB.clear()
        JOB.update(state="running", path=str(p), fraction=0.0, words="Starting", started=time.time())
    t = threading.Thread(target=_run, args=(str(p),), name="slide-library-import", daemon=True)
    _THREAD[0] = t
    t.start()
    return view()


def wait(timeout: float | None = None) -> None:
    """Wait for the running import (tests and the command line)."""
    t = _THREAD[0]
    if t is not None:
        t.join(timeout)


def api_view() -> dict:
    return view()


def api_action(body: dict) -> dict:
    """{"action": "add", "path"} | {"action": "pick"} | {"action": "cancel"} | {"action": "remove", "name"?} |
    {"action": "download_asset"} (the built-in library as a download, library_asset.py) | {"action": "check_online"}
    (fetch the online library now, in the background, library_online.py). Built-in items are never
    removed (ValueError with a plain message)."""
    act = (body or {}).get("action") or "add"
    if act == "add":
        return start(body.get("path") or "")
    if act == "pick":
        from meshpool_harness.ui import desktop as DK
        if not DK.has_folder_picker():
            return dict(view(), no_picker=True)
        try:
            path = DK.choose_folder(body.get("start", ""))
        except DK.PickerUnavailable:
            return dict(view(), no_picker=True)
        return start(path) if path else view()
    if act == "cancel":
        _CANCEL.set()
        return view()
    if act == "download_asset":
        from meshpool_harness import library_asset as LA
        if not LA.enabled():
            raise ValueError("The library download is off. Set MH_LIBRARY_ASSET_URL to turn it on.")
        try:
            LA.ensure()
        except LA.AssetError as e:
            from meshpool_harness.errors import why
            raise ValueError(why(str(e))) from e
        return view()
    if act == "check_online":
        from engines.forge import library_online as LO
        if not LO.on():
            raise ValueError("The online library is off. Unset MH_ONLINE_LIBRARY to turn it on.")
        LO.check_now()
        return view()
    if act == "remove":
        with LOCK:
            if JOB.get("state") == "running":
                raise ValueError("An import is running. Stop it first.")
        res = _lib().remove(str(body.get("name") or "").strip() or None)
        if not res["removed"]:
            raise ValueError(res["why"])
        with LOCK:
            JOB.clear()
            JOB.update(state="idle")
        return view()
    raise ValueError("Unknown action.")


def cli(argv: list[str]) -> int:
    """meshpool library [status] | list | add PATH [--no-thumbs] | remove [NAME] | export PATH | import PATH | sync"""
    if argv[:1] == ["add"]:
        _check_location()
    return _lib().main(argv or ["status"])
