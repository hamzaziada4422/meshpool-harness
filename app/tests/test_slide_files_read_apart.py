"""Slide files are never read by a second thread while a deck is drawn. python-pptx has one XML parser for the whole
process. One thread that reads with it while another searches or adds elements mixes up the names of the two files or
ends the process (lxml, GH-594). It ended two builds on Windows: the library was read ahead in a thread while the
finished deck was checked."""
import subprocess
import threading

import pytest
from pptx import Presentation
from pptx.util import Inches
from test_slide_library_share import make_lib

from engines.forge import component as CP
from engines.forge import kb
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


def test_the_registry_is_built_in_a_process_of_its_own(library):
    assert not RG.ensure()                                       # the deck that asks is drawn without it
    RG._BG["thread"].join(120)
    assert library == [] and RG.ensure()
