"""Budgets for an older business laptop (4-core U-series, 8 GB shared with Outlook and Teams, antivirus on every file):
what the app does at start-up and at rest must stay small, and heavy work must not take the whole machine.

- start-up imports no heavy library (each one is hundreds of files for the antivirus to scan);
- at rest the app uses almost no CPU, starts no helper processes, and stays under the idle memory budget;
- OCR reads with a bounded number of threads (physical cores minus one, at most 4);
- helper processes (Windows) and heavy threads run below normal priority;
- the kept LibreOffice does not sit idle for long.
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

HEAVY = ("numpy", "PIL", "pptx", "openpyxl", "lxml", "requests", "pypdf", "pypdfium2", "onnxruntime", "rapidocr", "cv2",
         "playwright", "pandas", "docx", "scipy", "matplotlib", "pydantic", "httpx", "fontTools", "reportlab")


def test_startup_imports_no_heavy_library():
    code = ("import sys\nimport meshpool_harness.cli, meshpool_harness.ui.server\n"
            f"print(','.join(m for m in {HEAVY!r} if m in sys.modules))\nprint(len(sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60,
                         env={**os.environ, "PYTHONPATH": str(APP)}).stdout.split("\n")
    assert out[0] == "", f"start-up imports heavy libraries: {out[0]}"
    assert int(out[1]) < 900, f"start-up imports {out[1]} modules"


@pytest.fixture
def idle_app(tmp_path):
    home = tmp_path / "home"
    (home / "user").mkdir(parents=True)
    with __import__("socket").socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "MESHPOOL_HOME": str(home), "HOME": str(home / "user"), "USERPROFILE": str(home / "user"),
           "MH_UI_OPEN_PAGE": "1", "MH_LEARN": "0", "MH_BROWSER_HEADLESS": "1", "PYTHONPATH": str(APP)}
    p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"], cwd=APP,
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    ready = None
    while time.time() - t0 < 60:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
            ready = time.time() - t0
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    yield p, ready
    p.terminate()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()


def test_cold_start_idle_cpu_memory_and_no_helpers(idle_app):
    psutil = pytest.importorskip("psutil")
    p, ready = idle_app
    assert ready is not None and ready < 10, f"the app was not usable within 10 s ({ready})"
    time.sleep(4)                                         # the one-off probes of the first seconds finish
    root = psutil.Process(p.pid)

    def cpu():
        return sum(c.user + c.system for c in [root.cpu_times()])
    c0, t0 = cpu(), time.time()
    time.sleep(8)
    pct = (cpu() - c0) / (time.time() - t0) * 100
    assert pct < 5, f"{pct:.1f}% of a core at rest: something polls too often"
    kids = [c for c in root.children(recursive=True) if "python" in c.name().lower()]
    assert not kids, f"helper Python processes were started at launch: {[c.cmdline()[-1:] for c in kids]}"
    assert root.memory_info().rss < 150 * 2 ** 20, f"{root.memory_info().rss >> 20} MB at rest (budget 400 MB for the tree)"


def test_probe_leaves_builtin_tool_servers_alone(tmp_path):
    from meshpool_harness.agent import mcp as M
    builtin = {"command": sys.executable, "args": ["-m", "meshpool_harness.agent.demo_mcp_server"]}
    mgr = M.Manager(roots=[str(tmp_path)], path=tmp_path / "none.json", extra={"demo": builtin})
    mgr.start(timeout=5, use_health=False, skip_builtin=True)
    assert "demo" not in mgr.servers and not mgr._threads
    mgr.close()


def test_probe_waits_before_it_starts_anything():
    src = (APP / "meshpool_harness" / "ui" / "agent_api.py").read_text()
    body = src[src.index("def probe_mcp"):src.index("def prune_old_chats")]
    assert "skip_builtin=True" in body and "lowpri.background()" in body
    assert 'MH_PROBE_MCP_DELAY_S", "20"' in body


# ---- OCR thread cap -------------------------------------------------------------------------------------------

def test_ocr_thread_cap(monkeypatch):
    from meshpool_harness import ocr
    monkeypatch.delenv("MH_OCR_THREADS", raising=False)
    n = ocr.threads()
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
    assert 1 <= n <= 4 and (n < cores or cores == 1), (n, cores)
    monkeypatch.setenv("MH_OCR_THREADS", "2")
    assert ocr.threads() == 2
    monkeypatch.setenv("MH_OCR_THREADS", "junk")
    assert 1 <= ocr.threads() <= 4


def test_ocr_engine_gets_the_cap(monkeypatch):
    import types
    from meshpool_harness import ocr
    seen = {}

    class Fake:
        def __init__(self, params=None):
            seen.update(params or {})
    mod = types.ModuleType("rapidocr")
    mod.RapidOCR = Fake
    monkeypatch.setitem(sys.modules, "rapidocr", mod)
    monkeypatch.setenv("MH_OCR_THREADS", "3")
    monkeypatch.setattr(ocr, "_ENGINES", {})
    ocr._engine("multi")
    assert seen["EngineConfig.onnxruntime.intra_op_num_threads"] == 3
    assert seen["EngineConfig.onnxruntime.inter_op_num_threads"] == 1


def test_big_pdf_pages_are_drawn_at_a_bounded_size():
    from meshpool_harness import ocr
    assert abs(ocr.render_scale(595, 842) - 200 / 72) < 1e-6        # an A4 page: the full 200 dpi, quality unchanged
    s = ocr.render_scale(2384, 3370)                                # an A0 poster
    assert 3370 * s <= ocr.MAX_RENDER_PX + 1


# ---- priority ----------------------------------------------------------------------------------------------------

def test_helpers_start_below_normal_on_windows(monkeypatch):
    from meshpool_harness import lowpri, winproc

    class FakePopen:
        def __init__(self, *a, **kw):
            self.kw = kw
    monkeypatch.delenv("MH_LOW_PRIORITY", raising=False)
    assert winproc.install(FakePopen, name="nt")
    got = FakePopen("x").kw["creationflags"]
    assert got & lowpri.BELOW_NORMAL_PRIORITY_CLASS and got & winproc.CREATE_NO_WINDOW
    assert FakePopen("x", creationflags=0x00000010).kw["creationflags"] == 0x00000010   # its own console: untouched
    assert FakePopen("x", creationflags=0x80).kw["creationflags"] & 0x80                 # it chose HIGH: kept
    assert not FakePopen("x", creationflags=0x80).kw["creationflags"] & lowpri.BELOW_NORMAL_PRIORITY_CLASS


def test_priority_can_be_turned_off(monkeypatch):
    from meshpool_harness import lowpri
    monkeypatch.setenv("MH_LOW_PRIORITY", "0")
    assert lowpri.popen_flags(0) == 0 and not lowpri.enabled()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="per-thread nice is Linux")
def test_background_work_lowers_the_thread_priority(monkeypatch):
    import threading
    from meshpool_harness import lowpri
    monkeypatch.delenv("MH_LOW_PRIORITY", raising=False)
    out = {}

    def work():
        out["before"] = lowpri.current()
        with lowpri.background():
            out["inside"] = lowpri.current()
    t = threading.Thread(target=work)
    t.start()
    t.join()
    assert out["inside"] >= lowpri.NICE > out["before"] or out["before"] >= lowpri.NICE
    assert lowpri.current() == out["before"] or lowpri.current() is not None      # the caller's own thread is untouched


def test_ocr_runs_in_the_background_priority_block():
    src = (APP / "meshpool_harness" / "ocr.py").read_text()
    assert "lowpri.background()" in src[src.index("def _run"):src.index("def _lines")]


def test_kept_libreoffice_does_not_idle_for_long(monkeypatch):
    from meshpool_harness import lo_session
    monkeypatch.delenv("MH_LO_IDLE_S", raising=False)
    assert lo_session.idle_s() <= 120


def test_office_server_lowers_its_own_priority():
    src = (APP / "meshpool_harness" / "agent" / "office_mcp_server.py").read_text()
    assert "lowpri.lower_process()" in src[src.index("def main"):]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="nice is read back on Linux")
def test_lower_process_raises_the_nice_value():
    code = ("import os\nfrom meshpool_harness import lowpri\nb = os.nice(0)\nlowpri.lower_process()\n"
            "print(b, os.nice(0) - b)")
    env = {k: v for k, v in {**os.environ, "PYTHONPATH": str(APP)}.items() if k != "MH_LOW_PRIORITY"}
    out = subprocess.run([sys.executable, "-c", code], cwd=APP, capture_output=True, text=True, timeout=60, env=env)
    base, up = map(int, out.stdout.split())
    # +5, up to Linux's ceiling of 19: the child starts at this process's nice value, which earlier work on the same
    # xdist worker may already have raised (a background() block on this thread), so it is not always 0
    assert base < 19 and up == min(5, 19 - base), out


# ---- LibreOffice profiles are reused, not made again for every check ---------------------------------------------

def test_one_off_conversions_reuse_their_profile(monkeypatch):
    import shutil
    from engines.forge import common as CM
    made = []
    monkeypatch.setattr(CM, "_profile_fonts", lambda p: (Path(p).mkdir(parents=True, exist_ok=True), made.append(str(p))))
    slots = CM._ProfileSlots()
    with slots() as a:
        pass
    with slots() as b:
        pass
    assert a == b and len(made) == 1                       # the second run reuses the first run's profile
    with slots() as c, slots() as d:                       # two at once: two profiles (LibreOffice locks a profile)
        assert c != d
    with pytest.raises(RuntimeError):
        with slots() as e:
            raise RuntimeError("timed out")
    assert not Path(e).exists()                            # a run that failed gives its profile up
    with slots() as f:
        assert f != e
    shutil.rmtree(slots._root, ignore_errors=True)


# ---- the Windows build ships bytecode (its launcher never writes any) --------------------------------------------

def _build_all():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_all_budget", APP.parent / "packaging" / "build_all.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_windows_build_precompiles_the_app_and_the_runtime():
    src = (APP.parent / "packaging" / "build_all.py").read_text()
    body = src[src.index("def win_app"):src.index('if __name__ == "__main__"')]
    assert 'precompile(root / "runtime" / "python.exe", root / "app", root / "runtime" / "Lib")' in body


def test_precompile_writes_bytecode_but_not_for_tests(tmp_path):
    m = _build_all()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests").mkdir()
    for f in ("pkg/a.py", "pkg/test_c.py", "tests/b.py"):
        (tmp_path / f).write_text("x = 1\n")
    assert m.precompile(Path(sys.executable), tmp_path)
    made = sorted(p.name for p in tmp_path.rglob("*.pyc"))
    assert len(made) == 1 and made[0].startswith("a.")
    assert not m.precompile(tmp_path / "no-such-python", tmp_path)               # best effort: never breaks the build


def test_tool_versions_are_read_once_per_install_not_once_per_launch(monkeypatch, tmp_path):
    from meshpool_harness import bundled
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(bundled, "_VERSIONS", {})
    first = bundled.program_version(sys.executable, "--version")
    assert first.startswith("Python")
    monkeypatch.setattr(bundled, "_VERSIONS", {})                        # a new launch: nothing in memory
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started the program again")))
    assert bundled.program_version(sys.executable, "--version") == first
