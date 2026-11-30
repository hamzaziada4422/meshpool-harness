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
    return {"library": _lib().counts(), "job": job, "picker": picker, "sources": _lib().sources()}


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
        from meshpool_harness.errors import plain
        with LOCK:
            JOB.update(state="failed", error=plain(e), finished=time.time())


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
    """{"action": "add", "path"} | {"action": "pick"} | {"action": "cancel"} | {"action": "remove", "name"?}. Built-in
    items are never removed (ValueError with a plain message)."""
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
    """meshpool library [status] | list | add PATH [--no-thumbs] | remove [NAME]"""
    if argv[:1] == ["add"]:
        _check_location()
    return _lib().main(argv or ["status"])
