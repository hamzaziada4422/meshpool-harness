"""The online slide library: fetched from an address into the data folder in the background, checked against its
checksum and manifest, searched with every other library as one, read-only, and off with MH_ONLINE_LIBRARY=0. The
libraries here are synthetic and served from a local test server."""
import hashlib
import sqlite3
import sys
import time
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import kb  # noqa: E402
from engines.forge import library as LIB  # noqa: E402
from engines.forge import library_online as LO  # noqa: E402
from engines.forge import library_share as SH  # noqa: E402
from test_slide_library_share import make_lib, server  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for k in ("MESHPOOL_KB", "MH_SHARED_LIBRARY", "MH_SHARED_LIBRARY_SHA256"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(LO, "_STARTED", {"run": False})


def _publish(tmp_path, monkeypatch, web, ids, name="online.zip"):
    lib = make_lib(tmp_path / ("src-" + "-".join(ids)), list(ids), "online")
    monkeypatch.setenv("MESHPOOL_KB", str(lib))                        # export it as if it were a user's library
    SH.export_library(web / name)
    monkeypatch.delenv("MESHPOOL_KB")
    (web / (name + ".sha256")).write_text(hashlib.sha256((web / name).read_bytes()).hexdigest() + "  " + name + "\n")


def test_off_in_tests_and_with_zero(monkeypatch):
    assert not LO.on()                                                  # conftest turns it off for every test
    assert kb.online_root() is None and kb.roots() == []
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "off")
    assert LO.sync()["synced"] is False


def test_default_address_is_the_public_repo(monkeypatch):
    monkeypatch.delenv("MH_ONLINE_LIBRARY", raising=False)
    assert LO.url() == LO.DEFAULT_URL and LO.DEFAULT_URL.startswith("https://raw.githubusercontent.com/")
    assert "meshpool-slide-library" in LO.DEFAULT_URL


def test_fetch_check_and_read_with_the_others(tmp_path, monkeypatch, server):
    web, base = server
    _publish(tmp_path, monkeypatch, web, ["o1", "o2", "same"])
    monkeypatch.setenv("MH_ONLINE_LIBRARY", base + "/online.zip")
    monkeypatch.setattr(LO, "_STARTED", {"run": True})                  # no background fetch in this test
    assert kb.online_root() is None                                      # not fetched yet: nothing, and no wait
    assert LO.sync()["synced"] and LO.installed()
    assert LO.sync()["synced"] is False                                  # already up to date
    rows = {r["id"]: r for r in kb.search(limit=50)}
    assert set(rows) == {"o1", "o2", "same"} and rows["o1"]["origin"] == kb.ONLINE
    assert kb.item_file("o1").read_bytes() == b"deck online o1"
    # the user's own library comes first, then built-in, then online; an id the user has hides the online copy
    home = tmp_path / "home"
    make_lib(home / "slide-library", ["same", "u1"], "mine")
    built = make_lib(tmp_path / "built", ["b1"], "builtin")
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", str(built))
    assert [o for o, _ in kb.roots()] == [kb.USER, kb.BUILTIN, kb.ONLINE]
    rows = {r["id"]: r for r in kb.search(limit=50)}
    assert set(rows) == {"same", "u1", "b1", "o1", "o2"}
    assert rows["same"]["origin"] == kb.USER and rows["o2"]["origin"] == kb.ONLINE
    # four libraries at once (shared too) still read as one
    shared = make_lib(tmp_path / "company", ["s1"], "company")
    monkeypatch.setenv("MH_SHARED_LIBRARY", str(shared))
    assert [o for o, _ in kb.roots()] == [kb.USER, kb.SHARED, kb.BUILTIN, kb.ONLINE]
    assert {r["id"] for r in kb.search(limit=50)} == {"same", "u1", "s1", "b1", "o1", "o2"}
    # read-only
    on = kb.online_location()
    snap = {str(p): p.stat().st_mtime_ns for p in on.rglob("*") if p.is_file()}
    with pytest.raises(PermissionError):
        kb.guard_write(on)
    assert LIB.remove_item("o1")["removed"] is False
    con = kb.connect()
    with pytest.raises(sqlite3.OperationalError):
        con.execute("INSERT INTO s3_main.items(id) VALUES ('x')")
    con.close()
    assert snap == {str(p): p.stat().st_mtime_ns for p in on.rglob("*") if p.is_file()}


def test_a_new_version_replaces_and_a_bad_one_is_refused(tmp_path, monkeypatch, server):
    web, base = server
    _publish(tmp_path, monkeypatch, web, ["o1"])
    monkeypatch.setenv("MH_ONLINE_LIBRARY", base + "/online.zip")
    monkeypatch.setattr(LO, "_STARTED", {"run": True})                  # no background fetch in this test
    assert LO.sync()["synced"]
    _publish(tmp_path, monkeypatch, web, ["o1", "o9"])
    assert LO.sync()["synced"] and {r["id"] for r in kb.search(limit=10)} == {"o1", "o9"}
    (web / "online.zip.sha256").write_text("0" * 64)                    # a checksum that does not match
    with pytest.raises(ValueError, match="checksum"):
        LO.sync(force=True)
    assert {r["id"] for r in kb.search(limit=10)} == {"o1", "o9"}       # the copy in use stays
    (web / "online.zip.sha256").write_text("not a checksum")
    with pytest.raises(ValueError, match="checksum"):
        LO.sync(force=True)


def test_background_fetch_once_a_run_and_daily(tmp_path, monkeypatch, server):
    web, base = server
    _publish(tmp_path, monkeypatch, web, ["o1"])
    monkeypatch.setenv("MH_ONLINE_LIBRARY", base + "/online.zip")
    assert LO.due()
    kb.roots()                                                           # asking starts one fetch in the background
    for _ in range(100):
        if LO.installed():
            break
        time.sleep(0.05)
    assert LO.installed() and LO._STARTED["run"]
    for _ in range(100):
        if LO.state().get("checked"):
            break
        time.sleep(0.05)
    assert not LO.due()                                                  # checked: no new check for a day
    monkeypatch.setattr(LO, "_STARTED", {"run": False})
    LO._save_state(checked=time.time() - LO.CHECK_EVERY - 5)
    assert LO.due()


def test_no_network_never_stops_a_deck(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "https://127.0.0.1:9/none.zip")
    LO._run()                                                            # what the background thread runs
    assert not LO.installed() and LO.state().get("error")
    monkeypatch.setattr(LO, "_STARTED", {"run": True})                  # one try a run: the next run tries again
    t = time.time()
    assert kb.roots() == [] and time.time() - t < 1


def test_settings_shows_it_and_check_now_fetches(tmp_path, monkeypatch, server):
    from meshpool_harness import slide_library as SLB
    web, base = server
    _publish(tmp_path, monkeypatch, web, ["o1", "o2"])
    monkeypatch.setenv("MH_ONLINE_LIBRARY", base + "/online.zip")
    monkeypatch.setattr(LO, "_STARTED", {"run": True})
    v = SLB.view()["online"]
    assert v["on"] and not v["installed"] and v["repo"] == LO.REPO
    SLB.api_action({"action": "check_online"})
    for _ in range(100):
        if not LO.status()["running"]:
            break
        time.sleep(0.05)
    v = SLB.view()["online"]
    assert v["installed"] and v["slides"] == 2 and not v["error"]
    monkeypatch.setenv("MH_ONLINE_LIBRARY", "0")
    with pytest.raises(ValueError, match="off"):
        SLB.api_action({"action": "check_online"})


def test_the_index_after_a_fetch_is_built_in_a_child_and_not_kept_in_the_apps_memory(tmp_path, monkeypatch, server):
    """0.0.36: built in the app's own process, the index stayed in its memory, 300 MB to 1.5 GB per app after its
    first library fetch. The child writes the cache file a deck reads, then exits."""
    from engines.forge import library_index as LI
    web, base = server
    _publish(tmp_path, monkeypatch, web, ["o1", "o2"])
    monkeypatch.setenv("MH_ONLINE_LIBRARY", base + "/online.zip")
    monkeypatch.setattr(LI, "_MEM", {})
    LO._run()
    assert LO.installed() and LI._MEM == {}                              # nothing held in this process
    assert LI._path(LI._signature()).is_file()                           # the child wrote the cache
    assert LI.index() is not None and len(LI._MEM) == 1                  # a deck reads it from the file
