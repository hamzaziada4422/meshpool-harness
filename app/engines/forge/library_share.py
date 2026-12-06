"""Share a slide library: export the user's own library to one archive, import it on another computer, and read a
company's shared library (MH_SHARED_LIBRARY: a folder, or an https address of an exported archive).

An export holds the user's own library only (items, labels.sqlite, thumbnails, ingested files) and a manifest with a
SHA-256 for every file. The built-in library is never read here. A shared library is downloaded and checked before it
is used, and it is only ever opened read-only."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from . import kb

FORMAT = "meshpool-slide-library"
MANIFEST = "manifest.json"
MARKER = ".meshpool-library"
SKIP_TOP = {".staging", MARKER}                       # never exported
MAX_FILES, MAX_BYTES = 200_000, 4 * 1024 ** 3
FROM_FILE = ".shared-from"                            # in the shared folder: the checksum of the archive it came from


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _kind(path: Path) -> str:
    n = path.name.lower()
    return "tar" if n.endswith((".tar.gz", ".tgz", ".tar")) else "zip"


def _own_files(r: Path) -> list[tuple[str, Path]]:
    """The files of the user's library folder as (relative name, path). No links, nothing from .staging."""
    builtin = Path(kb.BUILTIN_DIR).resolve()
    out = []
    for p in sorted(r.rglob("*")):
        rel = p.relative_to(r)
        if rel.parts[0] in SKIP_TOP or p.is_symlink() or not p.is_file():
            continue
        if builtin in p.resolve().parents:                 # never anything that lives in the built-in folder
            continue
        out.append((rel.as_posix(), p))
    return out


def export_library(dest) -> dict:
    """Write the user's own library to one archive (.zip, or .tar.gz when the name says so). ValueError with a plain
    message when there is nothing of the user's to export. Returns {"path", "files", "bytes"}."""
    r = kb.root()
    if r is None or Path(r).resolve() == Path(kb.BUILTIN_DIR).resolve():
        raise ValueError("You have not added a slide library of your own yet, so there is nothing to export. "
                         "The built-in library is never exported.")
    dest = Path(dest).expanduser()
    if dest.is_dir():
        dest = dest / "slide-library.zip"
    if dest.resolve() == r.resolve() or r.resolve() in dest.resolve().parents:
        raise ValueError("Choose a file outside the slide library folder.")
    files = _own_files(r)
    entries = [{"path": rel, "sha256": _sha_file(p), "bytes": p.stat().st_size} for rel, p in files]
    manifest = json.dumps({"format": FORMAT, "version": 1, "created": int(time.time()), "files": entries},
                          indent=1).encode()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    try:
        if _kind(dest) == "tar":
            with tarfile.open(tmp, "w:gz") as t:
                ti = tarfile.TarInfo(MANIFEST)
                ti.size, ti.mtime = len(manifest), int(time.time())
                t.addfile(ti, io.BytesIO(manifest))
                for rel, p in files:
                    t.add(p, arcname=rel, recursive=False)
        else:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(MANIFEST, manifest)
                for rel, p in files:
                    z.write(p, rel)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": str(dest), "files": len(files), "bytes": dest.stat().st_size}


def _bad_name(name: str) -> bool:
    n = name.replace("\\", "/")
    return (not n or n.startswith("/") or ".." in n.split("/") or re.match(r"^[A-Za-z]:", n) is not None
            or n.split("/")[0] in SKIP_TOP)


def _unpack(archive: Path, dest: Path) -> int:
    """Unpack an exported archive into the empty folder dest and check every file against the manifest. ValueError
    (and nothing left behind) when the archive is not an export, a file is missing, extra or changed."""
    dest.mkdir(parents=True, exist_ok=True)
    base = dest.resolve()
    try:
        if _kind(archive) == "tar":
            with tarfile.open(archive) as t:
                members = [m for m in t.getmembers() if m.isfile()]
                opener = lambda m: t.extractfile(m)                        # noqa: E731
                _extract(members, [m.name for m in members], [m.size for m in members], opener, base)
        else:
            with zipfile.ZipFile(archive) as z:
                infos = [i for i in z.infolist() if not i.is_dir()]
                _extract(infos, [i.filename for i in infos], [i.file_size for i in infos], z.open, base)
        mp = dest / MANIFEST
        if not mp.is_file():
            raise ValueError("This is not an exported meshpool slide library (no manifest).")
        man = json.loads(mp.read_text(encoding="utf-8"))
        if man.get("format") != FORMAT:
            raise ValueError("This is not an exported meshpool slide library.")
        listed = {}
        for e in man.get("files") or []:
            if _bad_name(str(e.get("path", ""))):
                raise ValueError("The archive lists a file name that is not allowed.")
            listed[e["path"]] = e
        have = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()} - {MANIFEST}
        if have != set(listed):
            raise ValueError("The archive does not match its manifest (files are missing or added).")
        for rel, e in listed.items():
            if _sha_file(dest / rel) != e.get("sha256"):
                raise ValueError(f"The file {rel} is damaged or was changed after the export.")
        mp.unlink()
        return len(listed)
    except (zipfile.BadZipFile, tarfile.TarError, json.JSONDecodeError, KeyError) as e:
        raise ValueError("That file is not a readable slide library archive.") from e


def _extract(members, names, sizes, opener, base: Path) -> None:
    if len(members) > MAX_FILES or sum(sizes) > MAX_BYTES:
        raise ValueError("The archive is too large.")
    for m, name, _ in zip(members, names, sizes):
        n = name.replace("\\", "/")
        if n == MANIFEST:
            pass
        elif _bad_name(n):
            raise ValueError("The archive holds a file name that is not allowed.")
        out = (base / n).resolve()
        if base not in out.parents:
            raise ValueError("The archive holds a file name that is not allowed.")
        out.parent.mkdir(parents=True, exist_ok=True)
        src = opener(m)
        if src is None:
            continue
        with src, open(out, "wb") as f:
            shutil.copyfileobj(src, f)


def import_archive(src) -> dict:
    """Unpack an exported archive as the user's own library, in the data folder. Only into a clean place: a library
    that already holds files is refused. Returns {"files", "path"}."""
    src = Path(src).expanduser()
    if not src.is_file():
        raise ValueError("That archive does not exist.")
    from . import library as LIB
    r = LIB.root()
    kb.guard_write(r)
    app = Path(__file__).resolve().parents[2]
    if r.resolve() == app or app in r.resolve().parents:
        raise ValueError("The slide library cannot be inside the app's folder. Set MESHPOOL_KB to another folder.")
    if r.exists() and any(r.iterdir()):
        raise ValueError("You already have a slide library. Run `meshpool library remove` first, or import on a "
                         "computer that has none.")
    r.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".import-", dir=r.parent))
    try:
        n = _unpack(src, tmp / "lib")
        if r.exists():
            r.rmdir()
        os.replace(tmp / "lib", r)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    (r / MARKER).write_text("A slide library made by meshpool. Remove it from Settings, Slide library.\n")
    LIB._forget()
    try:
        LIB.write_readme(r)
    except Exception:                                      # noqa: BLE001, S110 - the index never fails an import
        pass
    return {"files": n, "path": str(r)}


# ------------------------------------------------------------------ the company's shared library
def _local_host(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def _fetch(url: str, to: Path | None = None, limit: int = MAX_BYTES, timeout: float = 60) -> bytes | None:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and _local_host(u.hostname or "")):
        raise ValueError("MH_SHARED_LIBRARY must be a folder or an https address.")
    req = urllib.request.Request(url, headers={"User-Agent": "meshpool"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:         # noqa: S310 - scheme checked above
        total, buf = 0, io.BytesIO()
        f = open(to, "wb") if to is not None else None
        try:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError("The shared library download is too large.")
                (f or buf).write(chunk)
        finally:
            if f:
                f.close()
        return None if to is not None else buf.getvalue()


def expected_checksum(url: str) -> str:
    """The SHA-256 the archive must have: MH_SHARED_LIBRARY_SHA256, else the first word of <url>.sha256."""
    v = os.environ.get("MH_SHARED_LIBRARY_SHA256", "").strip().lower()
    if not v:
        data = _fetch(url + ".sha256", limit=4096, timeout=30) or b""
        words = data.decode("utf-8", "replace").split()
        v = words[0].lower() if words else ""
    if not re.fullmatch(r"[0-9a-f]{64}", v):
        raise ValueError("The shared library has no valid checksum. Set MH_SHARED_LIBRARY_SHA256 or publish "
                         "<address>.sha256.")
    return v


def sync_shared(force: bool = False) -> dict:
    """Download the archive at MH_SHARED_LIBRARY (an https address), check it against its checksum and the manifest,
    and keep it as <data folder>/shared-library. Nothing is used when a check fails (the old copy stays). A folder
    needs no download. Returns {"synced", "path", "files"?}."""
    v = os.environ.get("MH_SHARED_LIBRARY", "").strip()
    dest = kb.shared_location()
    if not v or dest is None:
        return {"synced": False, "path": "", "why": "MH_SHARED_LIBRARY is not set."}
    if not re.match(r"^https?://", v, re.I):
        return {"synced": False, "path": str(dest), "why": "A folder is read where it is."}
    want = expected_checksum(v)
    mark = dest / FROM_FILE
    if not force and mark.is_file() and mark.read_text().strip() == want and (dest / "library").is_dir():
        return {"synced": False, "path": str(dest), "why": "Already up to date."}
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".shared-", dir=dest.parent))
    try:
        arc = tmp / "download.bin"
        _fetch(v, to=arc)
        got = _sha_file(arc)
        if got != want:
            raise ValueError("The shared library does not match its checksum, so it was not used.")
        shutil.move(str(arc), str(arc.with_name("a" + (".tar.gz" if v.lower().endswith((".tgz", ".tar.gz")) else ".zip"))))
        arc = next(tmp.glob("a.*"))
        n = _unpack(arc, tmp / "lib")
        (tmp / "lib" / FROM_FILE).write_text(want + "\n")
        old = tmp / "old"
        if dest.exists():
            os.replace(dest, old)
        os.replace(tmp / "lib", dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    kb._EMPTY.clear()
    return {"synced": True, "path": str(dest), "files": n}
