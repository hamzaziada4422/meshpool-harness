"""Slide files are never read by a second thread while a deck is drawn. python-pptx has one XML parser for the whole
process. One thread that reads with it while another searches or adds elements mixes up the names of the two files or
ends the process (lxml, GH-594). It ended two builds on Windows: the library was read ahead in a thread while the
finished deck was checked."""
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pptx import Presentation
from pptx.util import Inches
from test_slide_library_share import make_lib

from engines.forge import apart, kb
from engines.forge import component as CP
from engines.forge import library_index as LX
from engines.forge.assets import registry as RG


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A library of two real slides with three boxes in a row, and the names of the threads of this process that read one."""
    lib = make_lib(tmp_path / "lib", ["r1", "r2"], "mine")
    monkeypatch.setenv("MESHPOOL_KB", str(lib))
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(LX, "_MEM", {})
    monkeypatch.setitem(RG._BG, "thread", None)
    kb.forget()
    for iid in ("r1", "r2"):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for i in range(3):
            slide.shapes.add_textbox(Inches(0.5 + 3 * i), Inches(3), Inches(2.5), Inches(1)).text_frame.text = f"Step {i} of the work"
        prs.save(kb.item_file(iid))
    kb.forget()
    read, load = [], CP.load
    monkeypatch.setattr(CP, "load", lambda iid: read.append(threading.current_thread().name) or load(iid))
    yield read
    kb.forget()


def test_the_library_is_read_ahead_in_a_process_of_its_own(library):
    LX.warm().join(120)
    assert library == []
    assert LX.candidates("text", 3) and library == []           # and the deck finds it there


def test_a_deck_that_asks_early_waits_for_that_process(library):
    LX.warm()
    assert LX.candidates("text", 3) and library == []


def test_a_library_that_could_not_be_read_ahead_is_read_by_the_deck(library, monkeypatch):
    def no_process(*a, **k):
        raise OSError("no process can be started")
    monkeypatch.setattr(subprocess, "Popen", no_process)
    LX.warm().join(120)
    assert library == []
    assert LX.candidates("text", 3)
    assert set(library) == {threading.current_thread().name}


def test_a_damaged_index_file_is_written_again_by_that_process(library):
    p = LX._path(LX._signature())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"version": ')
    LX.warm().join(120)
    assert library == []
    assert LX.candidates("text", 3) and library == []


def test_an_index_read_as_the_library_changes_is_not_taken_for_the_new_one(tmp_path, monkeypatch):
    now = iter(["old", "old"])
    monkeypatch.setattr(LX, "on", lambda: True)
    monkeypatch.setattr(LX, "_signature", lambda: next(now, "new"))
    monkeypatch.setattr(LX, "_path", lambda sig: tmp_path / sig)
    monkeypatch.setattr(LX, "_MEM", {})
    (tmp_path / "old").write_text(f'{{"version": {LX.VERSION}, "by": {{}}, "items": {{}}}}')
    LX.warm().join(20)
    assert list(LX._MEM) == ["old"]


def test_the_registry_is_built_in_a_process_of_its_own(library):
    assert not RG.ensure()                                       # the deck that asks is drawn without it
    RG._BG["thread"].join(120)
    assert library == [] and RG.ensure()


def test_the_house_slides_can_be_opened_before_the_registry_is_there(library, monkeypatch):
    """The process says the registry is ready the moment it has written it, and a deck may ask at that moment."""
    known = []

    def no_process(*a, **k):
        known.extend(CP.PATHS)
        raise OSError("no process can be started")
    monkeypatch.setattr(CP, "PATHS", {})
    monkeypatch.setattr(subprocess, "Popen", no_process)
    RG.ensure()
    RG._BG["thread"].join(120)
    assert known and set(known) == {r["id"] for r in RG._house_rows() if (RG.HOUSE / r["file"]).is_file()}


def test_that_process_downloads_nothing(tmp_path, monkeypatch):
    """The app does it. A second download beside it ended with the process and left its unfinished folder behind."""
    asked = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)

        def log_message(self, *a):
            pass
    site = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    try:
        for name in ("MH_ONLINE_LIBRARY", "MH_SHARED_LIBRARY"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{site.server_port}/{name}.zip")
        monkeypatch.delenv("MESHPOOL_KB", raising=False)
        monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
        apart.run("import threading\nfrom engines.forge import kb\nkb.roots()\n"
                  "[t.join(20) for t in threading.enumerate() if t.name == 'online-slide-library']\n")
        assert asked == []
    finally:
        site.shutdown()
        site.server_close()
