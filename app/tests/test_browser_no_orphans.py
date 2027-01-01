"""Audit 0.0.23, N4: "Chrome for Testing" processes were left running with no parent (PPID 1), one tree for 17 hours,
and a second Chromium sat in ~/Library/Caches/ms-playwright.

Playwright starts each browser as the leader of a process group of its own, so ending the browser server's group
(agent/mcp.py kill_tree) or a crash never reached it. Every browser meshpool starts is now handed to a guard that ends
its whole group when the process that started it ends, however it ends. Browsers an earlier crash left behind are ended
when browser use starts. The packaged app uses only the Chromium inside it, for every launch."""
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from meshpool_harness import browser_use as BU
from meshpool_harness import bundled
from meshpool_harness import config

APP = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(os.name == "nt" or shutil.which("sleep") is None, reason="process groups (POSIX)")

CHILD = textwrap.dedent("""
    import os, subprocess, sys, time
    sys.path.insert(0, sys.argv[1])
    from meshpool_harness import browser_use as BU
    # a browser as Playwright starts one: the leader of a process group of its own, with a helper in that group, and
    # it does not exit when the process that started it dies
    chrome = subprocess.Popen([sys.argv[2]], start_new_session=True)
    time.sleep(0.3)
    BU.guard_browsers()
    print(chrome.pid, flush=True)
    time.sleep(300)
""")


def _alive(pg: int) -> bool:
    return BU._group_alive(pg)            # a zombie nobody collected yet does not count


def _fake_chrome(tmp_path) -> str:
    """A script named "chrome" that starts a helper and waits: a browser main process and its renderer."""
    p = tmp_path / "chrome"
    p.write_text("#!/bin/sh\nsleep 300 &\nsleep 300\n")
    p.chmod(0o755)
    return str(p)


@posix
def test_a_browser_ends_with_the_process_that_started_it_even_when_that_process_is_killed(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", CHILD, str(APP), _fake_chrome(tmp_path)], stdout=subprocess.PIPE,
                             text=True, start_new_session=True)
    try:
        pg = int(child.stdout.readline().strip())
        assert _alive(pg)
        os.killpg(child.pid, signal.SIGKILL)          # what kill_tree does to the browser server; or a crash
        child.wait(10)
        end = time.time() + 10
        while _alive(pg) and time.time() < end:
            time.sleep(0.1)
        assert not _alive(pg), "the browser's process group outlived the process that started it"
    finally:
        for g in (child.pid,):
            try:
                os.killpg(g, signal.SIGKILL)
            except OSError:
                pass


@posix
def test_the_guard_forgets_browsers_that_closed_normally(tmp_path, monkeypatch):
    """A group that already ended is taken off the guard's list, so it never signals an id a new process got."""
    monkeypatch.setitem(BU._GUARD, "p", None)
    monkeypatch.setitem(BU._GUARD, "pgids", set())
    others = BU.browser_groups()             # browsers an earlier test on this xdist worker still has open
    fake = subprocess.Popen([_fake_chrome(tmp_path)], start_new_session=True)
    try:
        time.sleep(0.3)
        BU.guard_browsers()
        assert BU._GUARD["pgids"] - others == {fake.pid}
        os.killpg(fake.pid, signal.SIGKILL)
        fake.wait(5)
        end = time.time() + 5                # its `sleep` is killed too, but under load it can end a moment after the script
        while BU._group_alive(fake.pid) and time.time() < end:
            time.sleep(0.05)
        BU.guard_browsers()
        # the ended group is gone and every group still listed runs (a browser that another part of the run started
        # meanwhile may be listed: the full run under load failed on one, pgid 4823)
        assert fake.pid not in BU._GUARD["pgids"], BU._GUARD["pgids"]
        assert all(BU._group_alive(pg) for pg in BU._GUARD["pgids"]), BU._GUARD["pgids"]
    finally:
        try:
            os.killpg(fake.pid, signal.SIGKILL)
        except OSError:
            pass
        g = BU._GUARD.get("p")
        if g is not None:
            g.stdin.close()
            g.wait(10)


@posix
def test_a_real_chromium_is_guarded():
    exe = BU.find_playwright_chromium()
    try:
        import playwright  # noqa: F401
    except ImportError:
        exe = ""
    if not exe:
        pytest.skip("no Chromium on this computer")
    code = textwrap.dedent("""
        import sys, time
        sys.path.insert(0, sys.argv[1])
        from playwright.sync_api import sync_playwright
        from meshpool_harness import browser_use as BU
        pw = sync_playwright().start()
        b = BU.launch_chromium(pw, headless=True)
        print(",".join(str(g) for g in sorted(BU._GUARD["pgids"])), flush=True)
        time.sleep(300)
    """)
    child = subprocess.Popen([sys.executable, "-c", code, str(APP)], stdout=subprocess.PIPE, text=True,
                             start_new_session=True)
    try:
        line = child.stdout.readline().strip()
        groups = [int(g) for g in line.split(",") if g]
        assert groups, "the launched Chromium was not handed to the guard"
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(10)
        end = time.time() + 10
        while any(_alive(g) for g in groups) and time.time() < end:
            time.sleep(0.1)
        assert not any(_alive(g) for g in groups)
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:
            pass


class _P:
    def __init__(self, pid, ppid, exe, cmdline):
        self.info = {"pid": pid, "ppid": ppid, "exe": exe, "cmdline": cmdline}


@posix
def test_orphans_from_an_earlier_crash_are_ended_and_nothing_else(tmp_path, monkeypatch):
    import psutil
    home = tmp_path / "data"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    bdir = tmp_path / "app" / "vendor" / "browsers"
    exe = bdir / "chromium-1255" / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(BU, "_bundled_browsers", lambda: str(bdir))
    cache = "/Users/a/Library/Caches/ms-playwright/chromium-1255/chrome-mac/Chromium.app/Contents/MacOS/Chromium"
    procs = [
        _P(101, 1, str(exe), [str(exe), "--remote-debugging-pipe", "--user-data-dir=/tmp/x"]),     # app's own, orphaned
        _P(102, 1, cache, [cache, "--remote-debugging-pipe", f"--user-data-dir={home}/browser-profile/chromium"]),
        _P(103, 4242, str(exe), [str(exe), "--remote-debugging-pipe"]),          # its server is alive: not an orphan
        _P(104, 1, cache, [cache, "--remote-debugging-pipe", "--user-data-dir=/tmp/someone-elses"]),   # not ours
        _P(105, 1, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["Google Chrome"]),  # the user's
        _P(106, 1, str(exe), [str(exe), "--type=crashpad-handler"]),             # no pipe: never driven, left alone
        _P(107, 1, str(exe), [str(exe), "--type=renderer", "--user-data-dir=/tmp/x"]),   # a dead browser's renderer (0.0.36)
        _P(108, 1, cache, [cache, "--type=gpu-process", "--user-data-dir=/tmp/someone-elses"]),  # not ours
    ]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    monkeypatch.setattr(os, "getpgid", lambda pid: pid)
    killed = []
    monkeypatch.setattr(os, "killpg", lambda pg, sig: killed.append(pg))
    assert BU.reap_orphans() == 3
    assert killed == [101, 102, 107]


def test_the_packaged_app_uses_only_its_own_chromium(tmp_path, monkeypatch):
    appdir = tmp_path / "Resources" / "app"
    exe = appdir / "vendor" / "browsers" / "chromium-1255" / "chrome-linux64" / "chrome"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(config, "APP", appdir)
    monkeypatch.setattr(bundled, "packaged", lambda: True)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "users-own-cache"))   # from the user's shell
    monkeypatch.delenv("PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD", raising=False)
    monkeypatch.setattr(bundled, "_clear_lo_quarantine_soon", lambda: None)
    bundled.use_bundled_tools()
    assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == str(appdir / "vendor" / "browsers")
    assert os.environ["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] == "1"
    roots = BU.chromium_roots(platform="linux", home=str(tmp_path / "user"))
    assert roots == [str(appdir / "vendor" / "browsers")]                # never ~/.cache/ms-playwright as well
