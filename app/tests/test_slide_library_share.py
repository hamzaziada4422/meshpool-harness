"""Share a slide library: export and import, the company's shared library (folder or https address), and the rule that
an export never holds built-in material. The libraries here are synthetic and made in the test."""
import hashlib
import http.server
import json
import sqlite3
import sys
import threading
import warnings
import zipfile
from functools import partial
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import kb  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_share as SH  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for k in ("MESHPOOL_KB", "MH_SHARED_LIBRARY", "MH_SHARED_LIBRARY_SHA256"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")


def make_lib(folder: Path, ids: list[str], word: str, quality: int = 5) -> Path:
    """A small library: items in labels.sqlite's ingested table, a file and a thumbnail for each."""
    kb.create(folder)
    (folder / "files").mkdir(exist_ok=True)
    con = sqlite3.connect(folder / "library" / "labels.sqlite")
    con.executescript("""CREATE TABLE ingested(id TEXT PRIMARY KEY, grp TEXT, scope TEXT, category TEXT, subcategory TEXT,
        source TEXT, source_file TEXT, slide_no INT, title TEXT, text_sample TEXT, n_nodes INT, presets TEXT, colors TEXT,
        fonts TEXT, w_in REAL, h_in REAL, area_pct REAL, hash TEXT, file TEXT, thumb TEXT, tier TEXT);
        CREATE TABLE labels(id TEXT PRIMARY KEY, category TEXT, subcategory TEXT, descr TEXT, quality INT, usable INT,
        style TEXT, source TEXT);
        CREATE TABLE scores(id TEXT PRIMARY KEY, score REAL, parts TEXT);
        CREATE TABLE features(id TEXT PRIMARY KEY, dhash TEXT, vec TEXT);
        CREATE TABLE golden(id TEXT PRIMARY KEY, rank INT);""")
    for i in ids:
        (folder / "files" / f"{i}.pptx").write_bytes(f"deck {word} {i}".encode())
        (folder / "thumbs" / f"{i}.webp").write_bytes(b"thumb" + i.encode())
        con.execute("INSERT INTO ingested VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, "library", "full_slide", "process_flow", "", "t", f"{word}.pptx", 1, f"{word} process {i}",
                     f"{word} steps", 3, "", "", "", 10, 5, 50, "h" + i, f"files/{i}.pptx", f"thumbs/{i}.webp",
                     "business"))
        con.execute("INSERT INTO scores VALUES (?,?,?)", (i, 1.0, ""))
    con.commit()
    con.close()
    return folder


def _user(tmp_path, monkeypatch, ids=("u1", "u2")):
    home = tmp_path / "home"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    return make_lib(home / "slide-library", list(ids), "mine")


def _view(rows):
    return [(r["id"], r["origin"], r["title"]) for r in rows]


def test_export_import_round_trip(tmp_path, monkeypatch):
    mine = _user(tmp_path, monkeypatch)
    (mine / "00-READ-ME-FIRST.md").write_text("x")
    before = _view(kb.search(limit=50))
    assert len(before) == 2
    out = tmp_path / "out" / "lib.zip"
    res = SH.export_library(out)
    assert res["files"] >= 6
    z = zipfile.ZipFile(out)
    man = json.loads(z.read("manifest.json"))
    assert man["format"] == SH.FORMAT
    for e in man["files"]:
        assert hashlib.sha256(z.read(e["path"])).hexdigest() == e["sha256"]
    # a clean data folder
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home2"))
    kb._EMPTY.clear()
    assert kb.search(limit=50) == []
    SH.import_archive(out)
    assert _view(kb.search(limit=50)) == before
    assert kb.item_file("u1").read_bytes() == b"deck mine u1"
    assert kb.thumbnail("u2").read_bytes() == b"thumbu2"
    with pytest.raises(ValueError, match="already have"):
        SH.import_archive(out)                              # never into a library that exists
    tgz = tmp_path / "lib.tar.gz"
    SH.export_library(tgz)                                  # tar.gz works too
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home3"))
    SH.import_archive(tgz)
    assert _view(kb.search(limit=50)) == before


def test_import_refuses_a_changed_archive(tmp_path, monkeypatch):
    _user(tmp_path, monkeypatch)
    out = tmp_path / "lib.zip"
    SH.export_library(out)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(out) as src, zipfile.ZipFile(bad, "w") as dst:
        for i in src.infolist():
            data = src.read(i)
            dst.writestr(i, data + b"!" if i.filename.endswith("u1.pptx") else data)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home2"))
    with pytest.raises(ValueError, match="damaged"):
        SH.import_archive(bad)
    assert not (tmp_path / "home2" / "slide-library").exists()


def test_export_never_holds_built_in_files(tmp_path, monkeypatch):
    """Even with the built-in library on, an export holds none of its files (compared by hash)."""
    _user(tmp_path, monkeypatch)
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", str(kb.BUILTIN_DIR))
    assert any(o == kb.BUILTIN for o, _ in kb.roots())
    built_in = {hashlib.sha256(p.read_bytes()).hexdigest() for p in kb.BUILTIN_DIR.rglob("*")
                if p.is_file() and p.stat().st_size < 5_000_000}
    # Files every new library starts with (kb.create: the empty components.db) are not built-in material. The built-in
    # components.db is that empty table too, byte for byte when this computer's SQLite is the version that wrote it.
    blank = kb.create(tmp_path / "blank")
    built_in -= {hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(blank).rglob("*") if p.is_file()}
    assert built_in, "the built-in library holds files of its own"
    out = tmp_path / "lib.zip"
    SH.export_library(out)
    z = zipfile.ZipFile(out)
    got = {hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}
    assert not (got & built_in)
    assert not any("components.db" in n and "builtin" in n for n in z.namelist())
    # a user folder that is the built-in folder (or has no items of its own) exports nothing
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "empty"))
    with pytest.raises(ValueError, match="nothing to export"):
        SH.export_library(tmp_path / "none.zip")


def test_shared_library_order_and_read_only(tmp_path, monkeypatch):
    _user(tmp_path, monkeypatch, ("same", "u1"))
    shared = make_lib(tmp_path / "company", ["same", "s1"], "company")
    built = make_lib(tmp_path / "built", ["same", "s1", "b1"], "builtin")
    monkeypatch.setenv("MH_SHARED_LIBRARY", str(shared))
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", str(built))
    assert [o for o, _ in kb.roots()] == [kb.USER, kb.SHARED, kb.BUILTIN]
    rows = {r["id"]: r for r in kb.search(limit=50)}
    assert set(rows) == {"same", "u1", "s1", "b1"}
    assert rows["same"]["origin"] == kb.USER and "mine" in rows["same"]["title"]       # user > shared > built-in
    assert rows["s1"]["origin"] == kb.SHARED and rows["b1"]["origin"] == kb.BUILTIN
    assert kb.item_file("s1").read_bytes() == b"deck company s1" and shared in kb.item_file("s1").parents
    assert kb.thumbnail("s1").read_bytes() == b"thumbs1"
    # without a library of the user's own: shared first
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "nobody"))
    assert [r["origin"] for r in kb.search(limit=50) if r["id"] == "same"] == [kb.SHARED]
    # read-only: every write path refuses it, and nothing in it changes
    snap = {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in shared.rglob("*") if p.is_file()}
    monkeypatch.setenv("MESHPOOL_KB", str(shared))                    # a user folder that is the shared one
    for call in (lambda: kb.connect(write=True), lambda: LIB.write_readme(shared), lambda: LIB._db(shared)):
        with pytest.raises(PermissionError):
            call()
    monkeypatch.delenv("MESHPOOL_KB")
    con = kb.connect()
    with pytest.raises(sqlite3.OperationalError):
        con.execute("INSERT INTO bi_main.items(id) VALUES ('x')")
    con.close()
    assert LIB.remove_item("s1")["removed"] is False
    assert snap == {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in shared.rglob("*") if p.is_file()}


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture
def server(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(web)))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield web, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_shared_download_is_verified(tmp_path, monkeypatch, server):
    web, base = server
    lib = make_lib(tmp_path / "company", ["s1", "s2"], "company")
    monkeypatch.setenv("MESHPOOL_KB", str(lib))                       # export it as if it were a user's library
    SH.export_library(web / "co.zip")
    monkeypatch.delenv("MESHPOOL_KB")
    good = hashlib.sha256((web / "co.zip").read_bytes()).hexdigest()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_SHARED_LIBRARY", base + "/co.zip")
    # a wrong checksum: refused, nothing is used
    monkeypatch.setenv("MH_SHARED_LIBRARY_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        SH.sync_shared()
    assert kb.search() == [] and not (tmp_path / "home" / "shared-library").exists()
    # the right one, from the environment
    monkeypatch.setenv("MH_SHARED_LIBRARY_SHA256", good)
    assert SH.sync_shared()["synced"]
    assert {r["id"] for r in kb.search(limit=10)} == {"s1", "s2"} and kb.search()[0]["origin"] == kb.SHARED
    assert SH.sync_shared()["synced"] is False                         # already up to date
    # the checksum from <url>.sha256, and a tampered archive on the server is refused; the old copy stays
    monkeypatch.delenv("MH_SHARED_LIBRARY_SHA256")
    (web / "co.zip.sha256").write_text(good + "  co.zip\n")
    z = zipfile.ZipFile(web / "co.zip")
    with zipfile.ZipFile(web / "co.zip.tmp", "w") as dst:
        for i in z.infolist():
            d = z.read(i)
            dst.writestr(i, d + b"x" if i.filename.endswith("s1.pptx") else d)
    z.close()
    (web / "co.zip.tmp").replace(web / "co.zip")
    with pytest.raises(ValueError, match="checksum"):
        SH.sync_shared(force=True)
    assert {r["id"] for r in kb.search(limit=10)} == {"s1", "s2"}
    # a correct checksum over an archive whose files do not match its manifest is refused too
    (web / "co.zip.sha256").write_text(hashlib.sha256((web / "co.zip").read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="damaged"):
        SH.sync_shared(force=True)
    assert {r["id"] for r in kb.search(limit=10)} == {"s1", "s2"}


def test_shared_address_must_be_https(monkeypatch):
    monkeypatch.setenv("MH_SHARED_LIBRARY", "http://example.com/x.zip")
    monkeypatch.setenv("MH_SHARED_LIBRARY_SHA256", "a" * 64)
    with pytest.raises(ValueError, match="https"):
        SH.sync_shared(force=True)
