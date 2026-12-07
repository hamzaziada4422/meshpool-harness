"""A long app session, measured: several chats with the mock model while the file pane previews PDFs and office files
from several threads, the office files changing between rounds so each preview converts again. Every SAMPLE_S it
records the app's memory (RSS), the memory of everything it started (shared LibreOffice included), the soffice.bin
count and the threads. No paid calls (testkit/mock_llm.py on 8911).

    python testkit/soak_app.py APP_DIR PORT SECONDS OUT.json

APP_DIR is the app/ folder of the checkout to measure, so two versions run the same load."""
import json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request
from pathlib import Path

import psutil

APP, PORT, SECS, OUT = Path(sys.argv[1]).resolve(), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
B = f"http://127.0.0.1:{PORT}"
SAMPLE_S = 5.0
here = Path(__file__).resolve().parent
if not any("mock_llm.py 8911" in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])):
    subprocess.Popen([sys.executable, str(here / "mock_llm.py"), "8911", "/tmp/soak-mock.jsonl"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
home = Path(tempfile.mkdtemp(prefix="soak-home-"))
proj = Path(tempfile.mkdtemp(prefix="soak-proj-"))
(home / "meshpool.config").write_text("MESHPOOL_BASE_URL=http://127.0.0.1:8911/v1\nMESHPOOL_API_KEY=test-key-1234\n")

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
def office(round_no):
    prs = Presentation()
    for i in range(6):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = f"Slide {i} round {round_no}"
        s.placeholders[1].text = "Growth, margin and cash " * 5
    prs.save(proj / "deck.pptx")
    d = docx.Document()
    for i in range(30):
        d.add_paragraph(f"Paragraph {i} round {round_no} " * 8)
    d.save(proj / "memo.docx")
    wb = openpyxl.Workbook(); ws = wb.active
    for r in range(1, 60):
        ws.append([r, r * 2, f"=A{r}*B{r}+{round_no}"])
    wb.save(proj / "model.xlsx")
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
                    call(f"/api/preview?{q}&page={pg}&w=1000", raw=True)
                stats["previews"] += 1
            except Exception:
                stats["preview_errors"] += 1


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
        except Exception:
            stats["turn_errors"] += 1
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
            if nm.startswith("soffice") or nm == "oosplash" or "lo_shared" in " ".join(p.info["cmdline"] or []):
                out.append(p)
        except Exception:
            pass
    return out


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
        kid_rss = sum(k.memory_info().rss for k in kids if k.is_running())
        lo = office_procs()
        samples.append({"t": round(time.time() - t0, 1), "app_mb": round(own / 2**20, 1),
                        "children_mb": round(kid_rss / 2**20, 1),
                        "office_mb": round(sum(p.memory_info().rss for p in lo) / 2**20, 1),
                        "soffice_bin": sum(1 for p in lo if p.name() == "soffice.bin"),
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
left = [p.info for p in psutil.process_iter(["pid", "name"]) if (p.info["name"] or "").startswith("soffice")]
json.dump({"samples": samples, "stats": stats, "soffice_left_after_quit": len(left)}, open(OUT, "w"), indent=1)
shutil.rmtree(home, ignore_errors=True); shutil.rmtree(proj, ignore_errors=True)
print(json.dumps({"stats": stats, "soffice_left_after_quit": len(left)}))
