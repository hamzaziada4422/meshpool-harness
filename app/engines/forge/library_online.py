"""The online slide library: layout skeletons kept in their own repository and fetched into the data folder.

Nothing of it is in the installer. The first time a deck asks for the libraries (kb.roots()), a background thread
fetches the library archive from the repository (dist/meshpool-slide-library.zip), checks it against its published
SHA-256 and the manifest inside it (library_share._unpack), and keeps it as <data folder>/online-library. From then on it is read like
the built-in library: read-only, searched with every other library as one, its caches in kb.cache_dir(). It is checked
for a newer version at most once a day; a failed check or a machine with no network keeps the copy it has, and a
deck never waits for a download.

The items are skeletons: shapes, outlines, connectors and positions, with placeholder text, no pictures and theme
colour slots instead of a vendor's colours, so each one is drawn in the deck's own theme with the deck's own words.

    MH_ONLINE_LIBRARY        unset: the default address below; 0 or off: not used; an https address of an archive
                             exported by library_share (with <address>.sha256 beside it)
    meshpool library sync    fetches it now (and the shared library, when one is set)
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import kb

log = logging.getLogger("forge.library_online")
REPO = "hamzaziada4422/meshpool-slide-library"
DEFAULT_URL = f"https://raw.githubusercontent.com/{REPO}/main/dist/meshpool-slide-library.zip"
CHECK_EVERY = 24 * 3600                       # seconds between two checks for a newer version
MAX_BYTES = 1024 ** 3                         # an archive over 1 GB is refused
STATE = ".online-state.json"                  # beside the library folder: when it was last checked, and the checksum
_LOCK = threading.Lock()
_STARTED = {"run": False}


def url() -> str | None:
    v = os.environ.get("MH_ONLINE_LIBRARY", "").strip()
    if v.lower() in ("0", "off", "no", "none", "false"):
        return None
    return v or DEFAULT_URL


def on() -> bool:
    return url() is not None


def _state_path() -> Path:
    return kb.online_location().parent / STATE


def state() -> dict:
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def _save_state(**kw) -> None:
    st = {**state(), **kw}
    p = _state_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(st))
        tmp.replace(p)
    except OSError:
        pass


def installed() -> bool:
    return (kb.online_location() / "library" / "components.db").is_file()


def due() -> bool:
    """True when there is no copy yet, or the last check is older than a day."""
    return not installed() or time.time() - float(state().get("checked") or 0) > CHECK_EVERY


def sync(force: bool = False) -> dict:
    """Fetch the online library when it changed (or with force), check it, and swap it in. Returns
    {"synced", "path", "why"?, "files"?}. The copy in use stays when anything fails."""
    from . import library_share as LS
    u = url()
    dest = kb.online_location()
    if u is None:
        return {"synced": False, "path": "", "why": "The online library is off (MH_ONLINE_LIBRARY=0)."}
    if not re.match(r"^https://", u, re.I) and not re.match(r"^http://(localhost|127\.0\.0\.1)[:/]", u, re.I):
        return {"synced": False, "path": "", "why": "MH_ONLINE_LIBRARY must be an https address."}
    with _LOCK:
        data = LS._fetch(u + ".sha256", limit=4096, timeout=30) or b""
        words = data.decode("utf-8", "replace").split()
        want = words[0].lower() if words else ""
        if not re.fullmatch(r"[0-9a-f]{64}", want):
            raise ValueError("The online slide library has no valid checksum.")
        if not force and installed() and state().get("sha256") == want:
            _save_state(checked=time.time())
            return {"synced": False, "path": str(dest), "why": "Already up to date."}
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".online-", dir=dest.parent))
        try:
            arc = tmp / "a.zip"
            LS._fetch(u, to=arc, limit=MAX_BYTES, timeout=120)
            if LS._sha_file(arc) != want:
                raise ValueError("The online slide library does not match its checksum, so it was not used.")
            n = LS._unpack(arc, tmp / "lib")
            if not (tmp / "lib" / "library" / "components.db").is_file():
                raise ValueError("The online slide library archive holds no library.")
            old = tmp / "old"
            if dest.exists():
                os.replace(dest, old)
            os.replace(tmp / "lib", dest)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        _save_state(checked=time.time(), sha256=want, files=n)
        kb._EMPTY.clear()
        kb.forget()
        return {"synced": True, "path": str(dest), "files": n}


def _run() -> None:
    try:
        r = sync()
        if r.get("synced"):
            log.info("online slide library fetched: %s files", r.get("files"))
            # the shape index of every library is built here, in the background, not in the next deck's first draw
            # (about 30 s; the 0.0.36 gate's deck built it in the middle of drawing). Cached on disk after.
            _index_ahead()
    except Exception as e:                                 # noqa: BLE001 - no network or a bad archive never stops a deck
        _save_state(checked=time.time(), error=str(e)[:200])
        log.info("online slide library not fetched: %s", e)


def _index_ahead() -> None:
    """Build the library's shape index in a child process that writes the disk cache and exits. Built in the app's
    own process, the index stayed in its memory: 300 MB to 1.5 GB more in every app after its first library fetch
    (the 0.0.36 full test run ran out of memory on it). A deck reads the cache file; the deck builds it itself
    when this did not finish. Never raises."""
    import subprocess
    import sys
    # the child ends with the app: a test that stopped its app left the child building (1.5 GB each) until the
    # full test run ran out of memory. POSIX only; on Windows the child finishes the index and exits.
    code = ("import os, sys, threading, time\n"
            "sys.path[:0] = %r\n"
            "def _watch(parent=int(sys.argv[1])):\n"
            "    while os.getppid() == parent:\n"
            "        time.sleep(1)\n"
            "    os._exit(0)\n"
            "if os.name != 'nt':\n"
            "    threading.Thread(target=_watch, daemon=True).start()\n"
            "from engines.forge import library_index as LI\n"
            "LI.index()\n") % [x for x in sys.path if x]
    try:
        p = subprocess.Popen([sys.executable or "python3", "-c", code, str(os.getpid())], cwd=str(Path.home()),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            _, err = p.communicate(timeout=900)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise
        if p.returncode:
            log.info("slide library index not built ahead: %s", (err or b"").decode("utf-8", "replace")[-300:])
    except Exception as e:                                 # noqa: BLE001 - the deck builds it when it needs it
        log.info("slide library index not built ahead: %s", e)


def refresh_soon() -> None:
    """Start one background fetch per run when the library is missing or due a check. Never blocks."""
    if _STARTED["run"] or not on() or not due():
        return
    _STARTED["run"] = True
    threading.Thread(target=_run, name="online-slide-library", daemon=True).start()


def check_now() -> None:
    """Settings, Check now: one fetch in the background, whatever the time of the last check."""
    if not on() or _RUNNING.is_set():
        return
    def go():
        try:
            r = sync()
            _save_state(error="")
            log.info("online slide library: %s", r.get("why") or f"{r.get('files')} files")
        except Exception as e:                             # noqa: BLE001
            _save_state(checked=time.time(), error=str(e)[:200])
        finally:
            _RUNNING.clear()
    _RUNNING.set()                                         # set before the thread starts: Settings shows it at once
    threading.Thread(target=go, name="online-slide-library-now", daemon=True).start()


_RUNNING = threading.Event()


def status() -> dict:
    """What Settings shows: on or off, fetched or not, how many layouts, when it was last checked, the last error."""
    st = state()
    slides = 0
    if installed():
        try:
            import sqlite3
            con = sqlite3.connect(f"file:{kb.online_location() / 'library' / 'labels.sqlite'}?mode=ro", uri=True)
            try:
                slides = con.execute("SELECT count(*) FROM ingested").fetchone()[0]
            finally:
                con.close()
        except Exception:                                  # noqa: BLE001
            slides = 0
    return {"on": on(), "url": url() or "", "repo": REPO, "installed": installed(), "slides": slides,
            "path": str(kb.online_location()), "checked": st.get("checked"), "error": st.get("error", ""),
            "running": _RUNNING.is_set()}
