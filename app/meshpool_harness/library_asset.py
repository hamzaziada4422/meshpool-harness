"""The built-in slide library as a separate download (the "external library asset" mode). Off by default.

The built-in library (engines/forge/data/slide-library, think-cell material) can be shipped outside the app and the
repo: a release publishes slide-library-<version>.tar.zst (or .tar.gz) with a .sha256 file next to it, and the app
fetches it once.

    MH_LIBRARY_ASSET_URL     the archive's address (https://.../slide-library-<version>.tar.zst or .tar.gz). Unset:
                             the mode is off and nothing changes.
    MH_LIBRARY_ASSET_SHA256  the archive's SHA-256. Unset: read from <url>.sha256, published with the release.

A build can ship both values instead in meshpool_harness/library_asset.defaults.json ({"url": ..., "sha256": ...}).
The environment wins. The file does not exist in the repo, so the mode stays off.

The archive is checked against the SHA-256 before anything is unpacked. A file that does not match is deleted and never
unpacked. Entries with absolute paths, "..", links or special files are refused. The library is unpacked into
config.home()/slide-library-asset/<version>/, and from then on engines/forge/kb.builtin_root() reads it (unless
MESHPOOL_BUILTIN_KB is set). Until it is installed, the folder bundled with the app is used when it is there.

ensure() runs once on the first deck build (engines/forge/build.py) and from Settings (slide_library.api_action,
"download_asset"). It never raises from ensure_quietly(): a failed download must never stop a build.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from pathlib import Path, PurePosixPath

log = logging.getLogger("meshpool.library_asset")
ENV_URL, ENV_SHA = "MH_LIBRARY_ASSET_URL", "MH_LIBRARY_ASSET_SHA256"
DIR = "slide-library-asset"
MARKER = ".meshpool-asset.sha256"       # written last, inside <version>/: the folder is complete and verified
_NAME = re.compile(r"slide-library-(?P<ver>[A-Za-z0-9][A-Za-z0-9._+-]*?)\.tar\.(?P<ext>zst|gz)$")
_HEX = re.compile(r"\b([0-9a-fA-F]{64})\b")
TIMEOUT = 60
LOCK = threading.Lock()
_ONCE = {"done": False}


class AssetError(Exception):
    """A plain message for the user: why the library could not be downloaded or unpacked."""


DEFAULTS = Path(__file__).with_name("library_asset.defaults.json")   # optional; absent unless packaging adds it


def _defaults() -> dict:
    """{"url", "sha256"} that a build ships with the app, when packaging wrote the file; {} otherwise."""
    try:
        import json
        d = json.loads(DEFAULTS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def url() -> str:
    """MH_LIBRARY_ASSET_URL, else the url in library_asset.defaults.json when packaging shipped one."""
    return os.environ.get(ENV_URL, "").strip() or str(_defaults().get("url") or "").strip()


def _sha_setting() -> str:
    if os.environ.get(ENV_URL, "").strip():
        return os.environ.get(ENV_SHA, "").strip()
    return os.environ.get(ENV_SHA, "").strip() or str(_defaults().get("sha256") or "").strip()


def enabled() -> bool:
    return bool(url())


def base_dir() -> Path:
    try:
        from meshpool_harness import config as C
        return C.home() / DIR
    except Exception:                                      # noqa: BLE001 - the engine runs without the app too
        return Path.home() / ".meshpool" / DIR


def version(u: str | None = None) -> str:
    """The version named in the archive's file name (slide-library-<version>.tar.zst); "unversioned" otherwise."""
    name = (u or url()).split("?", 1)[0].split("#", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    m = _NAME.search(name)
    return m.group("ver") if m else "unversioned"


def _library_in(d: Path) -> Path | None:
    """The folder inside d that holds library/components.db: d itself, or its single top folder (slide-library/)."""
    if (d / "library" / "components.db").is_file():
        return d
    try:
        subs = [p for p in d.iterdir() if p.is_dir()]
    except OSError:
        return None
    if len(subs) == 1 and (subs[0] / "library" / "components.db").is_file():
        return subs[0]
    return None


def installed_root() -> Path | None:
    """The unpacked, verified library for the configured version, or None (mode off, or not installed yet). Cheap:
    kb.builtin_root() calls it often."""
    if not enabled():
        return None
    d = base_dir() / version()
    if not (d / MARKER).is_file():
        return None
    return _library_in(d)


def status() -> dict:
    """What Settings shows about the mode."""
    if not enabled():
        return {"state": "off"}
    r = installed_root()
    return {"state": "installed" if r else "not installed", "version": version(), "folder": str(r) if r else ""}


# ---------------------------------------------------------------------------------------------------------- download

def _open(u: str):
    req = urllib.request.Request(u, headers={"User-Agent": "meshpool"})
    return urllib.request.urlopen(req, timeout=TIMEOUT)    # noqa: S310 - the owner sets the address


def _expected_sha(u: str) -> str:
    v = _sha_setting()
    if v:
        m = _HEX.search(v)
        if not m:
            raise AssetError(f"{ENV_SHA} is not a SHA-256 checksum.")
        return m.group(1).lower()
    try:
        with _open(u + ".sha256") as r:
            text = r.read(4096).decode("utf-8", "replace")
    except Exception as e:                                 # noqa: BLE001
        raise AssetError(f"Could not read the checksum file ({u}.sha256). Set {ENV_SHA}.") from e
    m = _HEX.search(text)
    if not m:
        raise AssetError("The checksum file holds no SHA-256 checksum.")
    return m.group(1).lower()


def _download(u: str, dest: Path, want: str) -> None:
    """Stream u into dest and check the SHA-256. On a mismatch or any failure the partial file is deleted."""
    h = hashlib.sha256()
    try:
        with _open(u) as r, open(dest, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
                f.write(chunk)
    except Exception as e:                                 # noqa: BLE001
        dest.unlink(missing_ok=True)
        raise AssetError(f"Could not download the slide library: {e}") from e
    if h.hexdigest() != want:
        dest.unlink(missing_ok=True)
        raise AssetError("The downloaded slide library does not match its checksum. It was deleted and not used.")


# ------------------------------------------------------------------------------------------------------------ unpack

def _zstd_decoder():
    """A function that turns a .zst file object into a readable stream, or None when no decoder is installed."""
    try:
        import zstandard                                   # optional package
        return lambda f: zstandard.ZstdDecompressor().stream_reader(f)
    except ImportError:
        pass
    try:
        from compression import zstd                       # Python 3.14 and later
        return lambda f: zstd.ZstdFile(f)
    except ImportError:
        return None


def _to_tar(archive: Path, work: Path) -> Path:
    """A plain .tar for archive: .tar.gz and .tar are read as they are, .tar.zst is decompressed first."""
    if not archive.name.endswith(".zst"):
        return archive
    dec = _zstd_decoder()
    if dec is None:
        raise AssetError("This archive is zstd-compressed and no zstd decoder is installed. Use the .tar.gz archive.")
    out = work / "library.tar"
    with open(archive, "rb") as f, open(out, "wb") as o:
        shutil.copyfileobj(dec(f), o, 1 << 20)
    return out


def _check_member(m: tarfile.TarInfo) -> None:
    name = m.name.replace("\\", "/")
    p = PurePosixPath(name)
    if not name or p.is_absolute() or re.match(r"^[A-Za-z]:", name) or ".." in p.parts:
        raise AssetError(f"The archive holds an unsafe path ({m.name}). Nothing was unpacked.")
    if m.issym() or m.islnk():
        t = m.linkname.replace("\\", "/")
        tp = PurePosixPath(t)
        if not t or tp.is_absolute() or ".." in tp.parts:
            raise AssetError(f"The archive holds a link that points outside the library ({m.name}). Nothing was unpacked.")
    elif not (m.isfile() or m.isdir()):
        raise AssetError(f"The archive holds a special file ({m.name}). Nothing was unpacked.")


def unpack(archive: Path, dest: Path) -> Path:
    """Check every entry, then unpack archive into dest (which must not exist yet). Returns the library folder inside.
    Nothing is left behind when an entry is refused."""
    dest = Path(dest)
    work = Path(tempfile.mkdtemp(prefix=".unpack-", dir=dest.parent))
    try:
        tar_path = _to_tar(archive, work)
        mode = "r:gz" if tar_path.name.endswith(".gz") else "r:"
        try:
            with tarfile.open(tar_path, mode) as tf:
                members = tf.getmembers()
                for m in members:
                    _check_member(m)
                out = work / "out"
                out.mkdir()
                tf.extractall(out, members=members, filter="data")
        except tarfile.TarError as e:
            raise AssetError(f"The slide library archive could not be read: {e}") from e
        if _library_in(out) is None:
            raise AssetError("The archive holds no slide library (library/components.db is missing).")
        if dest.exists():
            shutil.rmtree(dest)
        out.rename(dest)
        return _library_in(dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------------------------------------------------ ensure

def _candidates(u: str) -> list[str]:
    """The archive addresses to try: the one set, then the .tar.gz twin when a .tar.zst cannot be decoded here."""
    if u.split("?", 1)[0].endswith(".tar.zst") and _zstd_decoder() is None and not _sha_setting():
        return [u.replace(".tar.zst", ".tar.gz", 1)]
    return [u]


def ensure() -> dict:
    """Download, verify and unpack the library when the mode is on and it is not installed yet. Returns status().
    Raises AssetError with a plain message when it fails."""
    if not enabled():
        return status()
    with LOCK:
        if installed_root() is not None:
            return status()
        u = _candidates(url())[0]
        want = _expected_sha(u)
        base = base_dir()
        base.mkdir(parents=True, exist_ok=True)
        ver = version()
        suffix = ".tar.gz" if u.split("?", 1)[0].endswith(".gz") else ".tar.zst"
        part = base / f".download-{ver}{suffix}"
        part.unlink(missing_ok=True)
        _download(u, part, want)
        try:
            dest = base / ver
            unpack(part, dest)
            (dest / MARKER).write_text(want + "\n", encoding="utf-8")
        finally:
            part.unlink(missing_ok=True)
        log.info("slide library %s installed in %s", ver, dest)
    return status()


def ensure_quietly() -> dict:
    """ensure() that never raises: errors go to the log. For the deck build."""
    try:
        return ensure()
    except Exception as e:                                 # noqa: BLE001 - a build must never fail on this
        log.warning("slide library download skipped: %s", e)
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "library_asset.ensure")
        return dict(status(), error=str(e))


def ensure_once() -> None:
    """ensure_quietly(), once per process (the first deck build)."""
    if _ONCE["done"] or not enabled():
        return
    _ONCE["done"] = True
    ensure_quietly()

