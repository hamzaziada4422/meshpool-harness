"""0.0.52, soak finding: the app process grew for as long as it ran while its live data did not. glibc kept the memory
that request and preview threads had freed (memtrim.py)."""
import ast
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import memtrim as MT

APP = Path(__file__).resolve().parents[1]

# 24 threads at once, each drawing "pages": 96 KB blocks, all freed but one small block at the top of each thread's
# heap, which is what stops glibc giving the heap back by itself
CHURN = """
import sys, threading
sys.path.insert(0, {app!r})
import psutil
from meshpool_harness import memtrim as MT
if {tuned}: MT.tune()
rss = lambda: psutil.Process().memory_info().rss / 2**20
base, keep, gate = rss(), [], threading.Barrier(24)
def work():
    blocks = [bytearray(96 * 1024) for _ in range(120)]
    gate.wait(); keep.append(bytearray(600)); blocks.clear(); gate.wait()
ts = [threading.Thread(target=work) for _ in range(24)]
[t.start() for t in ts]; [t.join() for t in ts]
if {tuned}: MT.trim()
print(round(rss() - base))
"""


def _grown(tuned: bool) -> int:
    code = textwrap.dedent(CHURN.format(app=str(APP), tuned=tuned))
    return int(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc's behaviour")
def test_memory_freed_by_threads_goes_back_to_the_computer():
    kept, after = _grown(False), _grown(True)
    assert kept > 60, f"the churn no longer reproduces the growth ({kept} MB kept): this test proves nothing"
    assert after < 25, f"{after} MB of freed memory was kept"


def test_the_loop_trims_only_after_growth_and_survives_an_error(monkeypatch):
    sizes = iter([100, 101, 200, 120, 125, 90, 110])       # MB at each look: trim, no, trim (120 after), no, no, trim
    trims = []

    def rss():
        try:
            v = next(sizes)
        except StopIteration:
            stop.set()
            raise RuntimeError("no more") from None
        return v * 2**20

    stop = threading.Event()
    monkeypatch.setattr(MT, "EVERY_S", 0.001)
    monkeypatch.setattr(MT, "_rss", rss)
    monkeypatch.setattr(MT, "trim", lambda: trims.append(1) or True)
    t = threading.Thread(target=MT._loop, args=(stop,), daemon=True)
    t.start(); t.join(10)
    assert not t.is_alive()
    assert len(trims) == 3


def test_what_one_check_of_a_deck_takes_is_given_back_soon(monkeypatch):
    """10 MB more and 15 seconds are enough. At 16 MB and a minute the app sat 40 MB higher through an hour's work."""
    sizes, trims, waits = iter([150, 145, 155]), [], []

    class Stop:
        def wait(self, s):
            waits.append(s)
            return len(waits) > 3

    monkeypatch.setattr(MT, "_rss", lambda: next(sizes) * 2**20)
    monkeypatch.setattr(MT, "trim", lambda: trims.append(1) or True)
    MT._loop(Stop())                                       # 150: trim, 145 after; 155: trim, and the sizes run out
    assert len(trims) == 2 and max(waits) <= 15


def test_start_is_once(monkeypatch):
    monkeypatch.setattr(MT, "_STARTED", [])
    monkeypatch.setattr(MT, "tune", lambda: True)

    def running():
        return {t for t in threading.enumerate() if t.name == "meshpool-memtrim"}
    others = running()                                     # an app another test started in this process has its own
    a = MT.start()
    try:
        assert MT.start() is a
        time.sleep(0.05)
        assert len(running() - others) == 1
    finally:
        a.set()


def test_a_heap_limit_the_user_set_is_kept(monkeypatch):
    monkeypatch.setenv("MALLOC_ARENA_MAX", "2")
    assert MT.tune() is False


def test_macos_asks_its_allocator_to_give_memory_back(monkeypatch):
    calls = []

    class Relief:
        def __call__(self, zone, goal):
            calls.append((zone, goal))
            return 0

    class Lib:
        malloc_zone_pressure_relief = Relief()

    monkeypatch.setattr(MT.sys, "platform", "darwin")
    monkeypatch.setattr(MT, "_libc", lambda: Lib)
    assert MT.trim() is True and calls == [(None, 0)]


def test_the_server_starts_it_before_any_other_thread():
    tree = ast.parse((APP / "meshpool_harness/ui/server.py").read_text(encoding="utf-8"))
    serve = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "serve")
    src = [ast.unparse(s) for s in serve.body]
    first_thread = next(i for i, s in enumerate(src) if "Thread(" in s)
    assert any("memtrim.start()" in s for s in src[:first_thread])
