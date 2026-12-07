"""The grader's click-through starts one browser per grade (not one per page) and runs in a process of its own that
is ended with its whole tree when it runs out of time (it was a daemon thread left running with its browser)."""
from __future__ import annotations

import contextlib
import os
import sys
import time
import types

import pytest

from meshpool_harness import ui_smoke as US
from meshpool_harness.agent import grader as GR


def test_one_browser_for_all_the_pages(monkeypatch):
    launched, closed, used = [], [], []

    class Browser:
        def close(self):
            closed.append(1)

        def new_context(self, **k):
            return "ctx"

    fake = types.ModuleType("playwright.sync_api")
    fake.sync_playwright = lambda: contextlib.nullcontext("pw")
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake)

    def smoke(pw, page, launch=None, view=None):
        b = launch()
        used.append(b.new_context())
        b.close()                                   # smoke() closes its browser when it is done
        return {"text": f"Click-through of {page}"}
    monkeypatch.setattr(US, "smoke", smoke)
    text = US.smoke_many(["a.html", "b.html", "c.html"], launch=lambda: launched.append(1) or Browser())
    assert launched == [1] and closed == [1] and used == ["ctx"] * 3
    assert text.splitlines() == ["Click-through of a.html", "Click-through of b.html", "Click-through of c.html"]


def _info(tmp_path):
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    return {"root": str(tmp_path), "files": ["index.html"]}


def test_the_child_process_answer_is_the_evidence(monkeypatch, tmp_path):
    monkeypatch.setattr(GR, "_smoke_cmd", lambda pages: [sys.executable, "-c",
                                                         "import sys; print('MUST FIX: x', sys.argv[1:])", *pages])
    out = GR.smoke_evidence(_info(tmp_path))
    assert out.startswith("MUST FIX: x") and "index.html" in out


@pytest.mark.skipif(os.name == "nt", reason="the grandchild check reads POSIX process state")
def test_a_click_through_out_of_time_is_ended_with_its_browser(monkeypatch, tmp_path):
    pidf = tmp_path / "pid"
    code = ("import subprocess, sys, time\n"
            "q = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
            f"open({str(pidf)!r}, 'w').write(str(q.pid)); time.sleep(120)\n")
    monkeypatch.setattr(GR, "_smoke_cmd", lambda pages: [sys.executable, "-c", code])
    t = time.time()
    assert GR.smoke_evidence(_info(tmp_path), seconds=2) == "(automatic click-through timed out)"
    assert time.time() - t < 15
    kid = int(pidf.read_text())

    def gone():
        try:
            os.kill(kid, 0)
        except OSError:
            return True
        try:
            with open(f"/proc/{kid}/stat", "rb") as f:
                return f.read().rsplit(b")", 1)[1].split()[0] == b"Z"
        except OSError:
            return False
    end = time.time() + 10
    while not gone() and time.time() < end:
        time.sleep(0.05)
    assert gone(), "the browser the click-through started outlived it"
