"""Performance probe for meshpool on slow, locked-down laptops (a GitHub windows-latest runner stands in for an older
ThinkPad: 4 cores, antivirus on). Runs from a source checkout and also on Linux and macOS.

    python packaging/win_perf_probe.py [--out win_perf_results.json] [--repeat 3] [--port-base 9460] [--skip a,b]
                                  [--profile deck]

Needs: the app's own requirements (packaging/requirements-cli.txt; psutil is in it), LibreOffice (MH_SOFFICE, plus
MH_ALLOW_SYSTEM_SOFFICE=1 outside a packaged app), optionally rapidocr + onnxruntime for the OCR step. It sets
PYTHONPATH, PYTHONUTF8 and MH_ALLOW_SYSTEM_SOFFICE for the programs it starts, and uses a throwaway MESHPOOL home.

Steps (--skip takes any of: env, imports, server, lo, deck, ocr):
  env      the machine: cores, memory, python, LibreOffice start time, antivirus state on Windows
  imports  cold and warm `import meshpool_harness.ui.server`, and python -X importtime (top modules)
  server   time from starting `meshpool_harness ui` to the first 200, then processes, memory, CPU, threads and file
           reads at 10 s and 30 s (the mock model from testkit/mock_llm.py stands in for the model)
  lo       one headless pptx to pdf and one xlsx recalculation through the app's own code, one-off and resident
  deck     build, check and draw a 10-slide deck with the app's deck engine, resident off and on: wall time, how many
           LibreOffice starts, peak memory, identical pictures or not, any error or timeout
  ocr      read one scanned page through meshpool_harness/ocr.py: time and peak threads

Every program the probe starts runs under a timeout and is killed with its children when it is up; a timeout is a
result in the table, never a hang. Internal: `--worker NAME` is how a step runs in its own process.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
IS_WIN = os.name == "nt"
MARK = "PROBE_JSON "        # a worker prints its result after this
STEP = "PROBE_STEP "        # ...and each finished step, so a timeout still shows how far it got
BEGIN = "PROBE_BEGIN "      # ...and each step as it starts, so a hang names its step

try:
    import psutil
except ImportError:         # the app's requirements include it; without it memory and process numbers are left out
    psutil = None


# ---------------------------------------------------------------- small helpers
def now() -> float:
    return time.perf_counter()


def r2(x):
    return None if x is None else round(float(x), 2)


def med(xs):
    xs = [x for x in xs if x is not None]
    return r2(statistics.median(xs)) if xs else None


def child_env(home: Path | None = None, **extra) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(APP) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["MH_ALLOW_SYSTEM_SOFFICE"] = "1"
    env["MH_LEARN"] = "0"
    env["MH_BROWSER_HEADLESS"] = "1"
    if home is not None:
        env["MESHPOOL_HOME"] = str(home)
        (home / "user").mkdir(parents=True, exist_ok=True)
        env["HOME"] = env["USERPROFILE"] = str(home / "user")
    env.update({k: str(v) for k, v in extra.items()})
    return env


def kill_tree(pid: int) -> None:
    if psutil is not None:
        try:
            root = psutil.Process(pid)
            procs = root.children(recursive=True) + [root]
        except psutil.Error:
            procs = []
        for p in procs:
            try:
                p.kill()
            except psutil.Error:
                pass
    elif IS_WIN:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def tree(pid: int):
    if psutil is None:
        return []
    try:
        root = psutil.Process(pid)
        return [root] + root.children(recursive=True)
    except psutil.Error:
        return []


def tree_stats(pid: int, seen_office: set | None = None) -> dict:
    """Processes, working set (MB), threads, CPU seconds and read operations of a process and everything it started."""
    n = rss = thr = reads = rbytes = 0
    cpu = 0.0
    for p in tree(pid):
        try:
            with p.oneshot():
                n += 1
                rss += p.memory_info().rss
                thr += p.num_threads()
                t = p.cpu_times()
                cpu += t.user + t.system
                try:
                    io = p.io_counters()
                    reads += io.read_count
                    rbytes += io.read_bytes
                except (psutil.Error, AttributeError):
                    pass
                if seen_office is not None and re.match(r"soffice(\.bin)?(\.exe)?$", p.name().lower()):
                    seen_office.add((p.pid, p.create_time()))
        except psutil.Error:
            continue
    return {"procs": n, "rss_mb": r2(rss / 1048576), "threads": thr, "cpu_s": r2(cpu), "reads": reads,
            "read_mb": r2(rbytes / 1048576)}


class Sampler(threading.Thread):
    """Samples a process tree every `every` seconds: peaks, and the sample nearest each requested time."""

    def __init__(self, pid: int, every: float = 0.25, at: tuple = (), files: bool = False):
        super().__init__(daemon=True)
        self.pid, self.every, self.at, self.want_files = pid, every, list(at), files
        self.stop = threading.Event()
        self.t0 = now()
        self.peak = {"procs": 0, "rss_mb": 0.0, "threads": 0}
        self.at_samples: dict = {}
        self.office: set = set()
        self.files: set = set()
        self.samples = 0

    def run(self):
        todo = list(self.at)
        while not self.stop.is_set():
            s = tree_stats(self.pid, self.office)
            self.samples += 1
            for k in self.peak:
                self.peak[k] = max(self.peak[k], s[k] or 0)
            t = now() - self.t0
            while todo and t >= todo[0]:
                self.at_samples[str(int(todo.pop(0)))] = {**s, "t": r2(t)}
            if self.want_files and self.samples % 2 == 0:      # open_files is slow on Windows: only where asked
                self._files()
            self.stop.wait(self.every)

    def _files(self):
        if psutil is None:
            return
        for p in tree(self.pid):
            try:
                for f in p.open_files():
                    self.files.add(f.path)
            except (psutil.Error, OSError):
                continue


def run_timed(cmd: list, env: dict, timeout: float, cwd: str | None = None, sample: bool = True,
              stdin_null: bool = True) -> dict:
    """Run a program to the end or the timeout (then kill its whole tree). Returns output lines, return code, wall time
    and, with psutil, the peak processes / memory / threads of the tree and how many LibreOffice engines it started."""
    t0 = now()
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL if stdin_null else None)
    lines: list[str] = []

    def pump():
        for ln in p.stdout:
            lines.append(ln.rstrip("\n"))
    th = threading.Thread(target=pump, daemon=True)
    th.start()
    smp = Sampler(p.pid) if (sample and psutil is not None) else None
    if smp:
        smp.start()
    timed_out = False
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(p.pid)
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            pass
    th.join(timeout=10)
    if smp:
        smp.stop.set()
        smp.join(timeout=5)
    out = {"rc": p.returncode, "timed_out": timed_out, "wall_s": r2(now() - t0), "lines": lines}
    if smp:
        out.update({"peak_procs": smp.peak["procs"], "peak_rss_mb": r2(smp.peak["rss_mb"]),
                    "peak_threads": smp.peak["threads"], "office_engines_seen": len(smp.office)})
    return out


def run_worker(name: str, timeout: float, home: Path, extra_env: dict | None = None, args: list | None = None) -> dict:
    """A step in its own Python (so memory, process and start counts belong to it alone). Returns the worker's own
    result plus what the probe saw from outside, and the steps it finished and the one it was in when it timed out."""
    env = child_env(home, **(extra_env or {}))
    r = run_timed([sys.executable, str(Path(__file__).resolve()), "--worker", name, *(args or [])], env, timeout,
                  cwd=str(APP))
    steps, begun, result = [], None, None
    for ln in r["lines"]:
        if ln.startswith(STEP):
            steps.append(json.loads(ln[len(STEP):]))
        elif ln.startswith(BEGIN):
            begun = ln[len(BEGIN):]
        elif ln.startswith(MARK):
            result = json.loads(ln[len(MARK):])
    out = {"worker": name, "rc": r["rc"], "timed_out": r["timed_out"], "wall_s": r["wall_s"],
           "peak_procs": r.get("peak_procs"), "peak_rss_mb": r.get("peak_rss_mb"),
           "peak_threads": r.get("peak_threads"), "office_engines_seen": r.get("office_engines_seen"),
           "steps": steps, "result": result}
    if r["timed_out"]:
        out["hung_in"] = begun
    if result is None and not r["timed_out"]:
        out["error_tail"] = r["lines"][-12:]
    return out


# ---------------------------------------------------------------- worker side
class Steps:
    """Runs named steps one at a time in this process, each reported as it finishes (or fails), time-limited."""

    def __init__(self):
        self.done: list[dict] = []

    def run(self, name: str, fn, limit: float = 300.0):
        print(BEGIN + name, flush=True)
        t0 = now()
        box: dict = {}

        def go():
            try:
                box["v"] = fn()
            except BaseException as e:      # noqa: BLE001 - a step that fails is a result
                box["e"] = f"{type(e).__name__}: {str(e)[:300]}"
        th = threading.Thread(target=go, daemon=True)
        th.start()
        th.join(limit)
        rec = {"step": name, "s": r2(now() - t0)}
        if th.is_alive():
            rec["timeout"] = True                    # the thread cannot be stopped; the parent kills the process
        elif "e" in box:
            rec["error"] = box["e"]
        else:
            rec["value"] = box.get("v")
        self.done.append(rec)
        print(STEP + json.dumps(rec, default=str), flush=True)
        return rec


STARTS: list = []


def count_office_starts() -> None:
    """Count every program named soffice the app starts (the one-off runs and the resident session's own start)."""
    orig = subprocess.Popen

    class Counting(orig):
        def __init__(self, args, *a, **k):
            try:
                first = args[0] if isinstance(args, (list, tuple)) else str(args).split()[0]
                if re.match(r"(soffice|libreoffice)(\.exe)?$", os.path.basename(str(first)).lower()):
                    STARTS.append(time.time())
            except Exception:       # noqa: BLE001
                pass
            super().__init__(args, *a, **k)
    subprocess.Popen = Counting


def make_small_pptx(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Revenue grew 12% on pricing"
    tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(2))
    tb.text_frame.text = "A small slide for timing one conversion."
    prs.save(str(path))


def make_small_xlsx(path: Path) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Year", "Revenue", "Cost", "Margin"])
    for i in range(2, 202):
        ws.append([2000 + i, 100 + i * 3, 60 + i * 2, f"=B{i}-C{i}"])
    ws["F1"] = "=SUM(D2:D201)"
    wb.save(str(path))


def office_exe() -> str | None:
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice()


def worker_lo() -> dict:
    """One headless conversion through each of the app's code paths."""
    count_office_starts()
    from engines.forge import common as FC
    from meshpool_harness import lo_session, soffice_cli, xl_values
    work = Path(tempfile.mkdtemp(prefix="wpp-lo-"))
    pptx, xlsx = work / "small.pptx", work / "small.xlsx"
    make_small_pptx(pptx)
    make_small_xlsx(xlsx)
    st = Steps()
    exe = office_exe()
    info = {"soffice": exe, "resident_enabled": lo_session.enabled()}
    if not exe:
        return {**info, "error": "no LibreOffice found (set MH_SOFFICE and MH_ALLOW_SYSTEM_SOFFICE=1)"}
    os.environ["MH_CONVERT_CACHE"] = "0"             # time the conversion, not the app's 10-minute result cache

    def pdf_once():
        out = work / f"o{len(STARTS)}"
        made = FC.soffice_convert(str(pptx), "pdf", str(out), 240)
        return {"ok": made.exists(), "bytes": made.stat().st_size if made.exists() else 0}

    def recalc_once():
        res = xl_values._recalculated(xlsx, 240)
        if res is None:
            return {"ok": False}
        wb, tmp = res
        v = wb.active["F1"].value
        shutil.rmtree(tmp, ignore_errors=True)
        return {"ok": v is not None, "value": v}

    def cli_once():
        rc = soffice_cli.main(["soffice", "--convert-to", "pdf", "--outdir", str(work / "cli"), str(pptx)])
        return {"rc": rc, "ok": (work / "cli" / "small.pdf").exists()}

    for i in range(3):
        st.run(f"pptx_to_pdf_{i + 1}", pdf_once, 280)
    for i in range(3):
        st.run(f"xlsx_recalc_{i + 1}", recalc_once, 280)
    st.run("soffice_cli_pptx_to_pdf", cli_once, 280)
    info["starts"] = len(STARTS)
    info["session"] = lo_session.stats()
    info["steps"] = st.done
    lo_session.kill_all()
    shutil.rmtree(work, ignore_errors=True)
    return info


def deck_slides(n: int = 10) -> list[dict]:
    """A 10-slide deck from the real slide plans the tests use (cover, summary, content pages, closing)."""
    fx = APP / "tests" / "fixtures" / "daniel019" / "slides.json"
    try:
        base = json.loads(fx.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        base = [{"archetype": "cover", "title": "Probe deck"},
                {"archetype": "argument_only", "title": "A page of points", "blocks": [{"text": "A point"}]},
                {"archetype": "closing", "title": "Thank you"}]
    head, tail = base[:2], base[-1:]
    body = base[2:-1] or base[1:2]
    out = list(head)
    i = 0
    while len(out) < n - 1:
        s = json.loads(json.dumps(body[i % len(body)]))
        s["title"] = f"{s.get('title', 'Page')} (page {len(out) + 1})"
        out.append(s)
        i += 1
    return (out + tail)[:n]


def pngs_summary(files) -> list:
    return [{"n": i + 1, "bytes": Path(p).stat().st_size, "sha": hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]}
            for i, p in files]


class DeckProfile:
    """Optional cProfile of the deck step (--profile deck). Every probe step runs in its own thread, so each step
    gets its own profile, started and stopped inside that thread; the profiles are added together at the end."""

    def __init__(self, on: bool):
        self.on = on
        self.profiles: list = []

    def wrap(self, fn):
        if not self.on:
            return fn
        import cProfile

        def go():
            pr = cProfile.Profile()
            self.profiles.append(pr)
            pr.enable()
            try:
                return fn()
            finally:
                pr.disable()
        return go

    def top(self, n: int = 40) -> list:
        """The n functions with the most cumulative time: where the time of the whole deck step goes."""
        if not self.on or not self.profiles:
            return []
        import pstats
        stats = pstats.Stats(*self.profiles)
        rows = []
        for (fn, line, name), (cc, nc, tt, ct, _callers) in stats.stats.items():
            f = fn.replace("\\", "/")
            if "/site-packages/" in f:
                f = f.split("/site-packages/", 1)[1]
            elif "/app/" in f:
                f = f.rsplit("/app/", 1)[1]
            else:
                f = "/".join(f.split("/")[-2:])
            rows.append({"function": f"{f}:{line}({name})", "calls": nc, "total_s": round(tt, 3),
                         "cumulative_s": round(ct, 3)})
        rows.sort(key=lambda r: -r["cumulative_s"])
        return rows[:n]


def worker_deck() -> dict:
    """Build, check and draw a 10-slide deck the way the agent's tools do, counting LibreOffice starts per step."""
    count_office_starts()
    from engines.forge import review, tools
    from engines.forge.render import render
    from meshpool_harness import lo_session
    work = Path(tempfile.mkdtemp(prefix="wpp-deck-"))
    deck = work / "deck.pptx"
    slides = deck_slides(10)
    info = {"soffice": office_exe(), "resident_enabled": lo_session.enabled(), "slides_planned": len(slides)}
    st = Steps()
    box: dict = {}
    prof = DeckProfile("deck" in {x.strip() for x in os.environ.get("PROBE_PROFILE", "").split(",")})

    def counted(name, fn, limit):
        before = len(STARTS)
        rec = st.run(name, prof.wrap(fn), limit)
        rec["office_starts"] = len(STARTS) - before
        return rec

    def build():
        res = render(slides, str(deck))
        from pptx import Presentation
        return {"slides": len(Presentation(str(deck)).slides), "errors": len((res or {}).get("errors") or [])}

    def check():
        txt, bad = tools.check_deck(str(deck), slide_count=10)
        unchecked = "not checked" in txt.lower()
        return {"bad": bool(bad), "report_chars": len(txt), "some_check_did_not_run": unchecked}

    def pictures():
        files = review.render_pngs(str(deck), str(work / "png"), width_px=1000)
        box["pngs"] = pngs_summary(files)
        return {"pictures": len(files)}

    def one_round(k: int):
        """What each repair or review round of the real deck build does: change a slide, draw, check, take pictures."""
        def go():
            s2 = json.loads(json.dumps(slides))
            s2[2 + k % 6]["title"] = str(s2[2 + k % 6].get("title", "")) + f" (revised {k})"
            render(s2, str(deck))
            txt, bad = tools.check_deck(str(deck), slide_count=10)
            files = review.render_pngs(str(deck), str(work / f"png{k}"), width_px=1000)
            return {"bad": bool(bad), "pictures": len(files), "some_check_did_not_run": "not checked" in txt.lower()}
        return go

    counted("build", build, 240)
    counted("check", check, 400)
    counted("pictures", pictures, 400)
    for k in range(1, int(os.environ.get("PROBE_DECK_ROUNDS", "5")) + 1):
        counted(f"round_{k}_revise_check_pictures", one_round(k), 400)
    info["office_starts_total"] = len(STARTS)
    if prof.on:
        info["profile_top40"] = prof.top(40)
    info["resident_session"] = lo_session.stats()
    info["steps"] = st.done
    info["pngs"] = box.get("pngs")
    info["slides_built"] = next((s.get("value", {}).get("slides") for s in st.done if s["step"] == "build"
                                 and isinstance(s.get("value"), dict)), None)
    info["errors"] = [f"{s['step']}: {s['error']}" for s in st.done if s.get("error")]
    info["timeouts"] = [s["step"] for s in st.done if s.get("timeout")]
    lo_session.kill_all()
    shutil.rmtree(work, ignore_errors=True)
    return info


def scanned_page_pdf(path: Path) -> str:
    """A scanned-looking page (text drawn into a picture, saved as a PDF holding only that picture)."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=34)
    except TypeError:
        font = ImageFont.load_default()
    d.text((120, 120), "Quarterly report: revenue and margin", fill="black", font=font)
    y = 220
    for i in range(1, 38):
        d.text((120, y), f"{i:02d}  North region sales were {100 + i * 7},{i * 13 % 90 + 10} in the period and "
               f"margin held at {20 + i % 9}.{i % 10} percent of revenue.", fill=(20, 20, 20), font=font)
        y += 52
    img.save(path, "PDF", resolution=200)
    return "generated page"


def worker_ocr() -> dict:
    from meshpool_harness import ocr
    info = {"installed": ocr.installed(), "available": ocr.available()}
    if not info["available"]:
        return {**info, "error": "rapidocr / onnxruntime are not installed"}
    work = Path(tempfile.mkdtemp(prefix="wpp-ocr-"))
    pdf = None
    for cand in sorted((ROOT / "testkit" / "ocr").glob("**/*.pdf")) if (ROOT / "testkit" / "ocr").is_dir() else []:
        pdf, info["source"] = cand, f"testkit/ocr/{cand.name}"
        break
    if pdf is None:
        pdf = work / "page.pdf"
        info["source"] = scanned_page_pdf(pdf)
    import onnxruntime
    info["onnxruntime"] = onnxruntime.__version__
    st = Steps()
    box: dict = {}

    def render_page():
        pages = list(ocr.pdf_page_images(pdf, [0], 200))
        box["img"] = pages[0][1]
        return {"pixels": list(getattr(box["img"], "size", []) or [])}

    def first_read():
        r = ocr.read_image(box["img"])
        return {"chars": len(r["text"]), "script": r["script"], "confidence": r["confidence"]}

    def second_read():
        r = ocr.read_image(box["img"])
        return {"chars": len(r["text"])}

    st.run("render_pdf_page", render_page, 120)
    if "img" in box:
        st.run("first_read_incl_model_load", first_read, 600)
        st.run("second_read_warm", second_read, 300)
    info["steps"] = st.done
    info["errors"] = [f"{s['step']}: {s['error']}" for s in st.done if s.get("error")]
    shutil.rmtree(work, ignore_errors=True)
    return info


WORKERS = {"lo": worker_lo, "deck": worker_deck, "ocr": worker_ocr}


def worker_main(name: str) -> int:
    try:
        res = WORKERS[name]()
    except BaseException as e:      # noqa: BLE001
        res = {"error": f"{type(e).__name__}: {str(e)[:400]}"}
    print(MARK + json.dumps(res, default=str), flush=True)
    os._exit(0)                      # a kept LibreOffice or a stuck step thread never holds the process open


# ---------------------------------------------------------------- parent side: the steps
def step_env(res: dict) -> None:
    info = {"os": platform.platform(), "python": sys.version.split()[0], "cpu_count": os.cpu_count(),
            "psutil": bool(psutil), "ci": bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")),
            "mh_soffice": os.environ.get("MH_SOFFICE")}
    if psutil:
        info["ram_gb"] = r2(psutil.virtual_memory().total / 2**30)
        info["ram_available_gb"] = r2(psutil.virtual_memory().available / 2**30)
        try:
            f = psutil.cpu_freq()
            info["cpu_mhz"] = int(f.current) if f else None
        except Exception:       # noqa: BLE001
            pass
    exe = os.environ.get("MH_SOFFICE") or shutil.which("soffice") or shutil.which("libreoffice")
    if exe:
        times = []
        for _ in range(3):
            r = run_timed([exe, "--version"], child_env(), 120, sample=False)
            times.append(r["wall_s"])
            info["soffice_version"] = (r["lines"] or [""])[0][:80]
            if r["timed_out"]:
                info["soffice_version_timed_out"] = True
                break
        info["soffice_version_s"] = times
    if IS_WIN:
        ps = ["powershell", "-NoProfile", "-Command",
              "$m=Get-MpComputerStatus; ($m.RealTimeProtectionEnabled, $m.AntivirusEnabled, $m.AMServiceEnabled, "
              "$m.IoavProtectionEnabled) -join ','"]
        try:
            r = run_timed(ps, child_env(), 60, sample=False)
            info["defender_realtime_av_ioav_service"] = (r["lines"] or [""])[-1][:80]
        except OSError as e:
            info["defender"] = f"not readable: {e}"
        try:
            r = run_timed(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | "
                           "Select-Object -First 1 Name,NumberOfCores,NumberOfLogicalProcessors | ConvertTo-Json "
                           "-Compress)"], child_env(), 60, sample=False)
            info["cpu"] = (r["lines"] or [""])[-1][:200]
        except OSError:
            pass
    res["env"] = info


def parse_importtime(text: str, top: int = 15) -> dict:
    rows = []
    for ln in text.splitlines():
        m = re.match(r"import time:\s+(\d+)\s+\|\s+(\d+)\s+\|\s(\s*)(\S.*)$", ln)
        if m:
            rows.append({"self_ms": round(int(m.group(1)) / 1000, 1), "cum_ms": round(int(m.group(2)) / 1000, 1),
                         "depth": len(m.group(3)) // 2, "module": m.group(4).strip()})
    cum = sorted(rows, key=lambda r: -r["cum_ms"])[:top]
    own = sorted(rows, key=lambda r: -r["self_ms"])[:top]
    return {"top_cumulative": cum, "top_self": own, "modules": len(rows)}


def step_imports(res: dict, repeat: int, home: Path) -> None:
    out: dict = {}
    cache = Path(tempfile.mkdtemp(prefix="wpp-pyc-"))        # empty: every module is compiled (cold); then reused (warm)
    code = "import meshpool_harness.ui.server"
    cold, warm = [], []
    for i in range(repeat):
        env = child_env(home, PYTHONPYCACHEPREFIX=cache)
        r = run_timed([sys.executable, "-c", code], env, 300, cwd=str(APP), sample=False)
        (cold if i == 0 else warm).append(r["wall_s"])
        if r["rc"] != 0:
            out.setdefault("errors", []).append((r["lines"] or [""])[-1][:300])
    for _ in range(repeat):                                  # the way a user runs it: the app's own .pyc files
        env = child_env(home)
        r = run_timed([sys.executable, "-c", code], env, 300, cwd=str(APP), sample=False)
        warm.append(r["wall_s"])
    # one interpreter start with nothing imported, to subtract from the above
    base = run_timed([sys.executable, "-c", "pass"], child_env(home), 60, cwd=str(APP), sample=False)
    out.update({"python_start_s": base["wall_s"], "cold_s": cold, "warm_s": warm, "cold_median_s": med(cold),
                "warm_median_s": med(warm)})
    env = child_env(home)
    r = run_timed([sys.executable, "-X", "importtime", "-c", code], env, 300, cwd=str(APP), sample=False)
    out["importtime"] = parse_importtime("\n".join(r["lines"]))
    shutil.rmtree(cache, ignore_errors=True)
    res["imports"] = out


def http_get(url: str, timeout: float = 3.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:       # noqa: BLE001
        return None


def step_server(res: dict, repeat: int, port_base: int, home: Path) -> None:
    runs = []
    mock_port = port_base + 9
    mock_log = home / "mock.jsonl"
    mock = subprocess.Popen([sys.executable, str(ROOT / "testkit" / "mock_llm.py"), str(mock_port), str(mock_log)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    try:
        for i in range(repeat):
            h = home / f"srv{i}"
            h.mkdir(parents=True, exist_ok=True)
            (h / "meshpool.config").write_text(
                f"MESHPOOL_BASE_URL=http://127.0.0.1:{mock_port}/v1\nMESHPOOL_API_KEY=test-key-1234\n", encoding="utf-8")
            port = port_base + i
            env = child_env(h, MH_UI_OPEN_PAGE="1", MESHPOOL_PRINT_LAUNCH_URL="1")
            logf = open(h / "app.log", "wb")
            t0 = now()
            p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"],
                                 cwd=str(APP), env=env, stdout=logf, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL)
            smp = Sampler(p.pid, every=0.5, at=(10, 25, 30), files=True)
            smp.start()
            run: dict = {"port": port}
            first_200 = None
            try:
                while now() - t0 < 120:
                    if p.poll() is not None:
                        run["exited_rc"] = p.returncode
                        break
                    if http_get(f"http://127.0.0.1:{port}/") == 200:
                        first_200 = now() - t0
                        break
                    time.sleep(0.1)
                run["first_200_s"] = r2(first_200)
                if first_200 is not None:
                    lat = []
                    for _ in range(5):
                        a = now()
                        http_get(f"http://127.0.0.1:{port}/")
                        lat.append((now() - a) * 1000)
                    run["page_ms_median"] = r2(statistics.median(lat))
                while now() - t0 < 31 and p.poll() is None:
                    time.sleep(0.25)
            finally:
                smp.stop.set()
                smp.join(timeout=5)
                kill_tree(p.pid)
                try:
                    p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    pass
                logf.close()
            run["at_10s"] = smp.at_samples.get("10")
            run["at_25s"] = smp.at_samples.get("25")
            run["at_30s"] = smp.at_samples.get("30")
            run["peak"] = smp.peak
            run["files_seen_open_sampled"] = len(smp.files)
            if run["at_25s"]:
                run["reads_by_25s"] = run["at_25s"].get("reads")
                run["read_mb_by_25s"] = run["at_25s"].get("read_mb")
            if first_200 is None:
                try:
                    run["log_tail"] = (h / "app.log").read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
                except OSError:
                    pass
            runs.append(run)
    finally:
        kill_tree(mock.pid)
    res["server"] = {"runs": runs, "first_200_median_s": med([r.get("first_200_s") for r in runs]),
                     "note": "reads = read operations by the app's processes (psutil io counters); files_seen_open is "
                             "a 0.5 s sample of open files, a lower bound"}


def step_lo(res: dict, home: Path) -> None:
    out = {}
    for resident in ("0", "1"):
        out[f"resident_{resident}"] = run_worker("lo", 900, home / f"lo{resident}", {"MH_LO_RESIDENT": resident})
    res["lo"] = out


def step_deck(res: dict, home: Path) -> None:
    out = {}
    for resident in ("0", "1"):
        out[f"resident_{resident}"] = run_worker("deck", 2400, home / f"deck{resident}", {"MH_LO_RESIDENT": resident})
    a = ((out["resident_0"].get("result") or {}).get("pngs")) or []
    b = ((out["resident_1"].get("result") or {}).get("pngs")) or []
    cmp = {"slides_off": len(a), "slides_on": len(b), "same_count": len(a) == len(b) and bool(a)}
    if a and b and len(a) == len(b):
        cmp["identical_pictures"] = sum(1 for x, y in zip(a, b) if x["sha"] == y["sha"])
        cmp["same_size_pictures"] = sum(1 for x, y in zip(a, b) if x["bytes"] == y["bytes"])
        cmp["max_size_diff_pct"] = r2(max(abs(x["bytes"] - y["bytes"]) / max(1, x["bytes"]) * 100
                                          for x, y in zip(a, b)))
    out["compare"] = cmp
    res["deck"] = out


def step_ocr(res: dict, home: Path) -> None:
    res["ocr"] = run_worker("ocr", 900, home / "ocr")


# ---------------------------------------------------------------- the table
def line(*cols, w=(44, 14, 14, 14, 14)):
    return "  ".join(str(c).ljust(w[i] if i < len(w) else 14) for i, c in enumerate(cols)).rstrip()


def table(res: dict) -> str:
    L = ["", "=" * 100, "meshpool performance probe", "=" * 100]
    e = res.get("env", {})
    L.append(f"machine: {e.get('os')}  python {e.get('python')}  cores {e.get('cpu_count')}  ram {e.get('ram_gb')} GB "
             f"(free {e.get('ram_available_gb')})  psutil {e.get('psutil')}")
    if e.get("soffice_version"):
        L.append(f"LibreOffice: {e['soffice_version']}   `soffice --version` times (s): {e.get('soffice_version_s')}")
    if e.get("defender_realtime_av_ioav_service"):
        L.append(f"Defender (realtime, antivirus, service, downloads/attachments): {e['defender_realtime_av_ioav_service']}")
    im = res.get("imports")
    if im:
        L += ["", "-- import meshpool_harness.ui.server --",
              f"python alone {im['python_start_s']} s | cold (no .pyc) {im['cold_s']} | warm {im['warm_s']}",
              "top 15 modules by cumulative import time (ms):"]
        for r in im["importtime"]["top_cumulative"]:
            L.append(f"  {r['cum_ms']:9.1f} cum  {r['self_ms']:8.1f} self   {r['module']}")
        L.append("top 8 by self time (ms):")
        for r in im["importtime"]["top_self"][:8]:
            L.append(f"  {r['self_ms']:9.1f} self  {r['module']}")
    sv = res.get("server")
    if sv:
        L += ["", "-- UI server start (mock model) --",
              line("run", "first 200 (s)", "procs 10s/30s", "MB 10s/30s", "cpu s 10s/30s")]
        for i, r in enumerate(sv["runs"]):
            a, b = r.get("at_10s") or {}, r.get("at_30s") or {}
            L.append(line(i + 1, r.get("first_200_s"), f"{a.get('procs')}/{b.get('procs')}",
                          f"{a.get('rss_mb')}/{b.get('rss_mb')}", f"{a.get('cpu_s')}/{b.get('cpu_s')}"))
            L.append(f"    threads 10s/30s {a.get('threads')}/{b.get('threads')}  reads by 25 s {r.get('reads_by_25s')} "
                     f"({r.get('read_mb_by_25s')} MB)  page {r.get('page_ms_median')} ms  exit {r.get('exited_rc')}")
        L.append(f"median first 200: {sv['first_200_median_s']} s")
    lo = res.get("lo")
    if lo:
        L += ["", "-- LibreOffice, one conversion each (cache off) --"]
        for k, w in lo.items():
            r = w.get("result") or {}
            L.append(f"{k}: wall {w['wall_s']} s  starts {r.get('starts')}  office processes seen {w.get('office_engines_seen')} "
                     f"peak {w.get('peak_rss_mb')} MB / {w.get('peak_procs')} procs  timed_out {w['timed_out']}  "
                     f"session {r.get('session')}")
            if r.get("error"):
                L.append(f"    ERROR {r['error']}")
            for s in r.get("steps", []):
                tag = "TIMEOUT" if s.get("timeout") else ("ERROR " + s["error"] if s.get("error") else
                                                            json.dumps(s.get("value"), default=str)[:70])
                L.append(f"    {s['step']:<28} {s['s']:>7} s  {tag}")
    dk = res.get("deck")
    if dk:
        L += ["", "-- 10-slide deck: build, check, pictures, revise (app's deck engine) --"]
        for k in ("resident_0", "resident_1"):
            w = dk[k]
            r = w.get("result") or {}
            L.append(f"MH_LO_RESIDENT={k[-1]}: wall {w['wall_s']} s  soffice starts {r.get('office_starts_total')}  "
                     f"office processes seen {w.get('office_engines_seen')}  peak {w.get('peak_rss_mb')} MB / "
                     f"{w.get('peak_procs')} procs  slides built {r.get('slides_built')}  "
                     f"timed_out {w['timed_out']}" + (f" in {w.get('hung_in')}" if w["timed_out"] else ""))
            for s in r.get("steps", []):
                tag = "TIMEOUT" if s.get("timeout") else ("ERROR " + s["error"] if s.get("error") else "ok")
                L.append(f"    {s['step']:<28} {s['s']:>7} s  starts {s.get('office_starts')}  {tag}")
            if r.get("error"):
                L.append(f"    ERROR {r['error']}")
            if r.get("profile_top40"):
                L.append("    top 40 functions by cumulative time (cProfile of build, check, pictures and the rounds):")
                L.append(f"    {'cum s':>8} {'self s':>8} {'calls':>8}  function")
                for pr_ in r["profile_top40"]:
                    L.append(f"    {pr_['cumulative_s']:8.2f} {pr_['total_s']:8.2f} {pr_['calls']:8d}  {pr_['function']}")
        L.append(f"outputs compared: {dk['compare']}")
    oc = res.get("ocr")
    if oc:
        r = oc.get("result") or {}
        L += ["", "-- OCR, one page --",
              f"wall {oc['wall_s']} s  peak threads {oc.get('peak_threads')}  peak {oc.get('peak_rss_mb')} MB  "
              f"timed_out {oc['timed_out']}  source {r.get('source')}"]
        if r.get("error"):
            L.append(f"    {r['error']}")
        for s in r.get("steps", []):
            L.append(f"    {s['step']:<28} {s['s']:>7} s  {s.get('error') or s.get('value')}")
    L.append("=" * 100)
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="win_perf_results.json")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--port-base", type=int, default=9460, help="servers use base..base+repeat-1, the mock base+9")
    ap.add_argument("--skip", default="", help="comma list of: env, imports, server, lo, deck, ocr")
    ap.add_argument("--deck-rounds", type=int, default=5, help="revise, check and draw rounds after the first build "
                    "(the real build runs up to about 3 repair and 3 review rounds, and the chat draws previews)")
    ap.add_argument("--profile", default="", help="comma list of steps to run under cProfile: deck (the top 40 "
                    "functions by cumulative time go into the JSON and the table)")
    ap.add_argument("--worker", default="")
    a = ap.parse_args(argv)
    if a.worker:
        return worker_main(a.worker)
    os.environ["PROBE_DECK_ROUNDS"] = str(a.deck_rounds)
    if a.profile:
        os.environ["PROBE_PROFILE"] = a.profile
    skip = {s.strip() for s in a.skip.split(",") if s.strip()}
    home = Path(tempfile.mkdtemp(prefix="wpp-home-"))
    res: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "repeat": a.repeat}
    steps = [("env", lambda: step_env(res)), ("imports", lambda: step_imports(res, a.repeat, home)),
             ("server", lambda: step_server(res, a.repeat, a.port_base, home)), ("lo", lambda: step_lo(res, home)),
             ("deck", lambda: step_deck(res, home)), ("ocr", lambda: step_ocr(res, home))]
    t0 = now()
    for name, fn in steps:
        if name in skip:
            continue
        s0 = now()
        print(f"[probe] {name} ...", flush=True)
        try:
            fn()
        except Exception as e:      # noqa: BLE001 - one step failing never loses the others
            res.setdefault("errors", {})[name] = f"{type(e).__name__}: {e}"
        print(f"[probe] {name} done in {now() - s0:.1f} s", flush=True)
        Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")   # kept after every step
    res["total_s"] = r2(now() - t0)
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(table(res))
    print(f"\nresults: {Path(a.out).resolve()}")
    shutil.rmtree(home, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
