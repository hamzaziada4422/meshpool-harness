"""The built-in slide library as a separate download (meshpool_harness/library_asset.py).

An archive is served from a local web server: the app downloads it, checks its SHA-256, unpacks it into the data
folder, and kb.builtin_root() then reads it. A tampered archive or one with an unsafe path is refused and nothing is
unpacked. Without MH_LIBRARY_ASSET_URL nothing changes. The libraries here are synthetic and made in the test."""
import functools
import hashlib
import http.server
import io
import sqlite3
import sys
import tarfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge import kb  # noqa: E402
from meshpool_harness import library_asset as LA  # noqa: E402
from meshpool_harness import slide_library as SL  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    for k in ("MESHPOOL_KB", "MESHPOOL_BUILTIN_KB", LA.ENV_URL, LA.ENV_SHA):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(LA._ONCE, "done", False)
    monkeypatch.setattr(LA, "DEFAULTS", tmp_path / "no-defaults.json")


@pytest.fixture
def server(tmp_path):
    """A local web server for tmp_path/www; yields (folder, base url)."""
    www = tmp_path / "www"
    www.mkdir()
    handler = functools.partial(_Quiet, directory=str(www))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield www, f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def _library(folder: Path) -> Path:
    """A tiny valid library: kb.create() and one item."""
    kb.create(folder)
    con = sqlite3.connect(folder / "library" / "components.db")
    con.execute("INSERT INTO items(id, grp, scope, category, title, tier) VALUES ('a1', 'sourced', 'full_slide', "
                "'process_flow', 'Three steps', 'business')")
    con.commit()
    con.close()
    return folder


def _tar_gz(src: Path, out: Path, extra=None) -> str:
    with tarfile.open(out, "w:gz") as tf:
        tf.add(src, arcname="slide-library")
        for info, data in extra or []:
            tf.addfile(info, io.BytesIO(data) if data is not None else None)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    Path(str(out) + ".sha256").write_text(f"{digest}  {out.name}\n")
    return digest


def test_the_repo_ships_no_defaults_file():
    assert not (ROOT / "meshpool_harness" / "library_asset.defaults.json").exists()


def test_packaged_defaults_file(tmp_path, monkeypatch):
    f = tmp_path / "defaults.json"
    f.write_text('{"url": "https://example.invalid/slide-library-4.5.tar.gz", "sha256": "' + "a" * 64 + '"}')
    monkeypatch.setattr(LA, "DEFAULTS", f)
    assert LA.enabled() and LA.version() == "4.5" and LA._expected_sha(LA.url()) == "a" * 64
    monkeypatch.setenv(LA.ENV_URL, "https://example.invalid/slide-library-5.tar.gz")
    assert LA.version() == "5" and LA._sha_setting() == ""         # the environment wins, the file's checksum is not used


def test_off_by_default_nothing_changes(tmp_path):
    before = kb.builtin_root()
    assert not LA.enabled() and LA.installed_root() is None and LA.status() == {"state": "off"}
    assert LA.ensure() == {"state": "off"}
    LA.ensure_once()
    assert kb.builtin_root() == before
    assert not LA.base_dir().exists()
    assert SL.view()["asset"] == {"state": "off"}
    with pytest.raises(ValueError):
        SL.api_action({"action": "download_asset"})


def test_download_verify_unpack_and_kb_uses_it(tmp_path, server, monkeypatch):
    www, base = server
    _tar_gz(_library(tmp_path / "src"), www / "slide-library-1.2.3.tar.gz")
    monkeypatch.setenv(LA.ENV_URL, f"{base}/slide-library-1.2.3.tar.gz")
    assert LA.version() == "1.2.3" and LA.status()["state"] == "not installed"
    bundled = kb.builtin_root()                                # the bundled folder is still used until installed
    assert bundled is None or kb.BUILTIN_DIR == bundled
    st = LA.ensure()
    assert st["state"] == "installed" and st["version"] == "1.2.3"
    r = kb.builtin_root()
    assert r is not None and (LA.base_dir() / "1.2.3") in [r, *r.parents]
    assert kb.search(category="process_flow", limit=5)[0]["id"] == "a1"
    assert not list(LA.base_dir().glob(".download-*")) and not list(LA.base_dir().glob(".unpack-*"))
    # a second call does nothing; MESHPOOL_BUILTIN_KB still wins
    assert LA.ensure()["state"] == "installed"
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    assert kb.builtin_root() is None


def test_checksum_from_the_environment_and_the_settings_action(tmp_path, server, monkeypatch):
    www, base = server
    digest = _tar_gz(_library(tmp_path / "src"), www / "slide-library-2.0.tar.gz")
    (www / "slide-library-2.0.tar.gz.sha256").unlink()
    monkeypatch.setenv(LA.ENV_URL, f"{base}/slide-library-2.0.tar.gz")
    monkeypatch.setenv(LA.ENV_SHA, digest.upper())
    out = SL.api_action({"action": "download_asset"})
    assert out["asset"]["state"] == "installed"
    assert LA.installed_root() is not None


def test_zstd_archive(tmp_path, server, monkeypatch):
    zstandard = pytest.importorskip("zstandard")
    www, base = server
    raw = tmp_path / "lib.tar"
    with tarfile.open(raw, "w") as tf:
        tf.add(_library(tmp_path / "src"), arcname="slide-library")
    out = www / "slide-library-3.tar.zst"
    out.write_bytes(zstandard.ZstdCompressor().compress(raw.read_bytes()))
    Path(str(out) + ".sha256").write_text(hashlib.sha256(out.read_bytes()).hexdigest() + "\n")
    monkeypatch.setenv(LA.ENV_URL, f"{base}/{out.name}")
    assert LA.ensure()["state"] == "installed"
    assert kb.builtin_root() == LA.installed_root()


def test_tampered_archive_is_refused_and_deleted(tmp_path, server, monkeypatch):
    www, base = server
    arc = www / "slide-library-1.0.tar.gz"
    _tar_gz(_library(tmp_path / "src"), arc)
    arc.write_bytes(arc.read_bytes() + b"tampered")
    monkeypatch.setenv(LA.ENV_URL, f"{base}/{arc.name}")
    before = kb.builtin_root()
    with pytest.raises(LA.AssetError, match="checksum"):
        LA.ensure()
    assert not (LA.base_dir() / "1.0").exists()
    assert not list(LA.base_dir().iterdir())                  # the partial download is gone too
    assert LA.installed_root() is None and kb.builtin_root() == before
    # the build's call never raises
    LA.ensure_once()
    with pytest.raises(ValueError, match="checksum"):
        SL.api_action({"action": "download_asset"})


@pytest.mark.parametrize("name,kind,link", [
    ("../evil.txt", tarfile.REGTYPE, ""),
    ("/tmp/evil.txt", tarfile.REGTYPE, ""),
    ("slide-library/out", tarfile.SYMTYPE, "../../../etc/passwd"),
    ("slide-library/abs", tarfile.SYMTYPE, "/etc/passwd"),
    ("slide-library/hard", tarfile.LNKTYPE, "../outside"),
])
def test_unsafe_entries_are_refused_and_nothing_is_unpacked(tmp_path, server, monkeypatch, name, kind, link):
    www, base = server
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, link
    data = b"x" if kind == tarfile.REGTYPE else None
    info.size = len(data or b"")
    arc = www / "slide-library-9.tar.gz"
    _tar_gz(_library(tmp_path / "src"), arc, extra=[(info, data)])
    monkeypatch.setenv(LA.ENV_URL, f"{base}/{arc.name}")
    with pytest.raises(LA.AssetError):
        LA.ensure()
    assert not (LA.base_dir() / "9").exists()
    assert sorted(p.name for p in LA.base_dir().iterdir()) == []
    assert not (tmp_path / "evil.txt").exists() and LA.installed_root() is None
