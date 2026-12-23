"""A long app session, measured: several chats with the mock model while the file pane previews PDFs and office files
from several threads, the office files changing between rounds so each preview converts again. Every SAMPLE_S it
records the app's memory (RSS), the memory of everything it started (shared LibreOffice included), the soffice.bin
count and the threads. No paid calls (testkit/mock_llm.py on 8911, or on SOAK_MOCK_PORT).

    python testkit/soak_app.py APP_DIR PORT SECONDS OUT.json

APP_DIR is the app/ folder of the checkout to measure, so two versions run the same load.
Exit code 1 when the app died, a turn failed, 0.1% of the previews or more failed, LibreOffice was left after quit, or
(in a run of 20 minutes or more) the app's memory in the last 5 minutes is over 10% above minutes 10 to 15."""
import json, os, shutil, statistics, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

import psutil

APP, PORT, SECS, OUT = Path(sys.argv[1]).resolve(), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
B = f"http://127.0.0.1:{PORT}"
SAMPLE_S = 5.0
MOCK = os.environ.get("SOAK_MOCK_PORT", "8911")
here = Path(__file__).resolve().parent
if not any(f"mock_llm.py {MOCK}" in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])):
    subprocess.Popen([sys.executable, str(here / "mock_llm.py"), MOCK, f"/tmp/soak-mock-{MOCK}.jsonl"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
home = Path(tempfile.mkdtemp(prefix="soak-home-"))
proj = Path(tempfile.mkdtemp(prefix="soak-proj-"))
(home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{MOCK}/v1\nMESHPOOL_API_KEY=test-key-1234\n")

# ---- files the pane previews
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
for n in range(3):
    c = canvas.Canvas(str(proj / f"report{n}.pdf"), pagesize=A4)
    for i in range(8):
        for k in range(40):
            c.setFillColorRGB((k % 5) / 5, (i % 3) / 3, .3)
            c.drawString(40, 800 - k * 19, f"Report {n} page {i} line {k} " * 3)
        c.showPage()
    c.save()
import docx, openpyxl
from pptx import Presentation
def put(save, name):
    """Save beside the file, then swap it in, as Word, Excel and PowerPoint do: a half-written file is not the app's fault."""
    tmp = proj / f".new-{name}"
    save(tmp)
    os.replace(tmp, proj / name)
def office(round_no):
    prs = Presentation()
    for i in range(6):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = f"Slide {i} round {round_no}"
        s.placeholders[1].text = "Growth, margin and cash " * 5
    put(prs.save, "deck.pptx")
    d = docx.Document()
    for i in range(30):
        d.add_paragraph(f"Paragraph {i} round {round_no} " * 8)
    put(d.save, "memo.docx")
    wb = openpyxl.Workbook(); ws = wb.active
    for r in range(1, 60):
        ws.append([r, r * 2, f"=A{r}*B{r}+{round_no}"])
    put(wb.save, "model.xlsx")
office(0)

env = dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), MESHPOOL_PRINT_LAUNCH_URL="1",
           HOME=str(home / "user"), MH_BROWSER_HEADLESS="1", MH_LEARN="0", MH_ALLOW_SYSTEM_SOFFICE="1",
           MH_LO_IDLE_S="600")
log = open(f"/tmp/soak-app-{PORT}.log", "w")
# SOAK_WRAP=script.py: run the app through a wrapper (e.g. one that traces allocations and dumps them on SIGUSR1,
# which this script sends after the first minute and again at the end)
wrap = os.environ.get("SOAK_WRAP")
app = subprocess.Popen([sys.executable, *([wrap] if wrap else ["-m", "meshpool_harness"]), "ui", "--port", str(PORT),
                        "--no-browser"],
                       cwd=str(APP), env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
sys.path.insert(0, str(here))
for _ in range(120):
    try:
        urllib.request.urlopen(B + "/", timeout=2); break
    except Exception:
        time.sleep(0.5)
from ui_token import token
TOK = token(B)


def call(p, body=None, t=120, raw=False):
    r = urllib.request.Request(B + p, data=None if body is None else json.dumps(body).encode(),
                               headers={"X-Meshpool-Token": TOK, "Content-Type": "application/json"})
    data = urllib.request.urlopen(r, timeout=t).read()
    return data if raw else json.loads(data or b"{}")


call("/api/projects", {"action": "add", "path": str(proj)})
stop = threading.Event()
stats = {"previews": 0, "preview_errors": 0, "turns": 0, "turn_errors": 0, "app_died": None}


def page(url):
    """One page's picture. The file changed since its page count was read: "Still converting", so ask again, as the
    file pane does."""
    for _ in range(120):
        try:
            return call(url, raw=True)
        except urllib.error.HTTPError as e:
            if b"Still converting" not in e.read() or stop.is_set():
                raise
            time.sleep(0.5)
    raise TimeoutError(url)


def previews(names):
    while not stop.is_set():
        for nm in names:
            q = "root=" + urllib.parse.quote(str(proj)) + "&path=" + urllib.parse.quote(nm)
            try:
                m = call("/api/preview?" + q)
                for _ in range(60):                       # an office file converts in the background
                    if stop.is_set() or m.get("total") or m.get("error") or m.get("kind") not in ("office", None):
                        break
                    time.sleep(0.5); m = call("/api/preview?" + q)
                for pg in range(min(int(m.get("total") or 0), 4)):
                    page(f"/api/preview?{q}&page={pg}&w=1000")
                stats["previews"] += 1
            except Exception as e:
                if stop.is_set():
                    return                               # cut off by the end of the run
                stats["preview_errors"] += 1
                print(json.dumps({"preview_error": f"{nm}: {e!r}"[:300]}), flush=True)


def chats(k):
    v = call("/api/agent", {"workdir": str(proj), "harness": "meshpool-work", "kind": "cowork", "mode": "auto"})
    sid = v["id"]
    i = 0
    while not stop.is_set():
        try:
            call(f"/api/agent/{sid}/send", {"text": f"Summarise report{k % 3}.pdf in three lines, take {i}"})
            end = time.time() + 120
            while time.time() < end and not stop.is_set():
                time.sleep(1.0)
                v = call(f"/api/agent/{sid}?since=0")
                if v["state"] in ("idle", "error"):
                    break
            stats["turns"] += 1
        except Exception as e:
            if stop.is_set():
                return                                   # cut off by the end of the run, as in previews()
            stats["turn_errors"] += 1
            print(json.dumps({"turn_error": repr(e)[:300]}), flush=True)
            time.sleep(2)
        i += 1
        if i % 10 == 0:                                   # a fresh chat now and then, as people do
            sid = call("/api/agent", {"workdir": str(proj), "harness": "meshpool-work", "kind": "cowork",
                                      "mode": "auto"})["id"]


def touch():
    r = 0
    while not stop.wait(45):
        r += 1
        office(r)


ts = [threading.Thread(target=previews, args=(n,), daemon=True) for n in
      (["report0.pdf", "report1.pdf"], ["report2.pdf", "deck.pptx"], ["memo.docx", "model.xlsx"], ["report1.pdf", "deck.pptx"])]
ts += [threading.Thread(target=chats, args=(k,), daemon=True) for k in range(3)]
ts += [threading.Thread(target=touch, daemon=True)]
[t.start() for t in ts]
samples, t0 = [], time.time()
ap = psutil.Process(app.pid)


def office_procs():
    out = []
    for p in psutil.process_iter(["name", "cmdline", "environ"]):
        try:
            nm = p.info["name"] or ""
            if (nm.startswith("soffice") or nm == "oosplash" or "lo_shared" in " ".join(p.info["cmdline"] or [])) \
                    and (p.info["environ"] or {}).get("MESHPOOL_HOME") == str(home):      # this run's, nobody else's
                out.append(p)
        except Exception:
            pass
    return out


def rss(p) -> int:
    """A helper's memory; 0 when it ended between being listed and being read (this used to end the whole run early)."""
    try:
        return p.memory_info().rss
    except psutil.Error:
        return 0


marked = False
while time.time() - t0 < SECS:
    time.sleep(SAMPLE_S)
    if wrap and not marked and time.time() - t0 > 60:
        os.kill(app.pid, 10)                             # SIGUSR1: the wrapper's baseline
        marked = True
    if app.poll() is not None:
        stats["app_died"] = app.returncode
        break
    try:
        kids = ap.children(recursive=True)
        own = ap.memory_info().rss
        kid_rss = sum(rss(k) for k in kids)
        lo = office_procs()
        samples.append({"t": round(time.time() - t0, 1), "app_mb": round(own / 2**20, 1),
                        "children_mb": round(kid_rss / 2**20, 1),
                        "office_mb": round(sum(rss(p) for p in lo) / 2**20, 1),
                        "soffice_bin": sum(1 for p in lo if p.info["name"] == "soffice.bin"),
                        "threads": ap.num_threads(), "fds": ap.num_fds(), **stats})
        print(json.dumps(samples[-1]), flush=True)
    except psutil.NoSuchProcess:
        stats["app_died"] = app.poll()
        break
stop.set()
time.sleep(1)
if wrap and app.poll() is None:
    os.kill(app.pid, 10)
    time.sleep(20)
app.terminate()
try:
    app.wait(20)
except subprocess.TimeoutExpired:
    app.kill()
time.sleep(3)
left = [p for p in office_procs() if p.info["name"].startswith("soffice")]


def verdict() -> list:
    """What makes this run a failure, in words (empty: it passed)."""
    bad = []
    if stats["app_died"] is not None:
        bad.append(f"the app stopped by itself (exit {stats['app_died']})")
    if not samples or samples[-1]["t"] < SECS - 60:
        bad.append(f"the run ended after {samples[-1]['t'] if samples else 0:.0f} of {SECS:.0f} seconds")
    if stats["turn_errors"] or not stats["turns"]:
        bad.append(f"{stats['turn_errors']} of {stats['turns'] + stats['turn_errors']} turns failed")
    if not stats["previews"] or stats["preview_errors"] / stats["previews"] >= 0.001:
        bad.append(f"{stats['preview_errors']} preview errors in {stats['previews']}")
    if left:
        bad.append(f"{len(left)} LibreOffice left after quit")
    early = [x["app_mb"] for x in samples if 600 <= x["t"] < 900]
    late = [x["app_mb"] for x in samples if x["t"] >= SECS - 300]
    if SECS >= 1200 and early and late and statistics.median(late) > 1.10 * statistics.median(early):
        bad.append(f"memory went from {statistics.median(early):.0f} MB (minutes 10 to 15) to "
                   f"{statistics.median(late):.0f} MB (last 5 minutes)")
    return bad


bad = verdict()
json.dump({"samples": samples, "stats": stats, "soffice_left_after_quit": len(left), "failures": bad}, open(OUT, "w"), indent=1)
shutil.rmtree(home, ignore_errors=True); shutil.rmtree(proj, ignore_errors=True)
print(json.dumps({"stats": stats, "soffice_left_after_quit": len(left), "failures": bad}))
sys.exit(1 if bad else 0)
