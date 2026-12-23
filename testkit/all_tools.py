"""Every tool of the app at work: first each one alone, with what it takes in memory and time, then many chats using all
of them at once while the file pane previews the same files. No paid calls: the stand-in model (mock_llm.py) is told
which tools to call; the tools themselves are the real ones, on real files.

    python testkit/all_tools.py APP_DIR PORT SECONDS OUT.json [CHATS]

Exit code 1 when the app died, a turn failed, a tool that works on local files answered with an error, a tool crashed
inside, or a helper was left running after quit."""
import http.server, json, os, random, re, shutil, statistics, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request
from pathlib import Path

import psutil

APP, PORT, SECS, OUT = Path(sys.argv[1]).resolve(), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
CHATS = int(sys.argv[5]) if len(sys.argv) > 5 else 6
B, MOCK, here = f"http://127.0.0.1:{PORT}", os.environ.get("SOAK_MOCK_PORT", "8921"), Path(__file__).resolve().parent
import socket
with socket.socket() as sk:
    if sk.connect_ex(("127.0.0.1", PORT)) == 0:
        sys.exit(f"port {PORT} is taken: an app left from another run?")
home, proj = Path(tempfile.mkdtemp(prefix="tools-home-")), Path(tempfile.mkdtemp(prefix="tools-proj-"))
mock = subprocess.Popen([sys.executable, str(here / "mock_llm.py"), MOCK, str(home / "mock.jsonl")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
(home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{MOCK}/v1\nMESHPOOL_API_KEY=test-key-1234\n")


def files(d: Path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(d / "report.pdf"), pagesize=A4)
    for i in range(12):
        for k in range(40):
            c.drawString(40, 800 - k * 19, f"Revenue {2020 + i} {k * 137} margin {k}% " * 2)
        c.showPage()
    c.save()
    import docx, openpyxl
    from PIL import Image, ImageDraw
    from pptx import Presentation
    im = Image.new("RGB", (1600, 1000), "white")
    ImageDraw.Draw(im).text((80, 80), "Invoice 4471  Total 1,250.00", fill="black", font_size=60)
    im.save(d / "scan.png")
    im.save(d / "scan.pdf")
    prs = Presentation()
    for i in range(6):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = f"Sales grew {i + 3}% in region {i}", "Growth, margin and cash"
    prs.save(d / "deck.pptx")
    w = docx.Document()
    for i in range(40):
        w.add_paragraph(f"Paragraph {i} about the plan. " * 6)
    w.save(d / "memo.docx")
    for name, g in (("model.xlsx", 0.05), ("model2.xlsx", 0.07)):
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Inputs"
        ws.append(["Growth", g]); ws.append(["Price", 10])
        c2 = wb.create_sheet("Calc"); c2.append(["Year", "Units", "Revenue"])
        for r in range(2, 400):
            c2.append([2000 + r, 100 if r == 2 else f"=B{r - 1}*(1+Inputs!B1)", f"=B{r}*Inputs!B2"])
        wb.save(d / name)
    (d / "sales.csv").write_text("month,region,sales\n" + "".join(f"2026-{m:02d},{r},{m * k * 11}\n" for m in range(1, 13) for k, r in enumerate("ABCD", 1)))
    (d / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (d / "page.html").write_text("<h1>Orders</h1><input placeholder=Date><button>Send</button><select><option>One<option>Two</select>" + "<p>line</p>" * 200)


files(proj)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(proj))

    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
threading.Thread(target=web.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{web.server_port}/page.html"
MD = "# Plan\n\nRevenue rose.\n\n| Year | Sales |\n|---|---|\n| 2025 | 10 |\n| 2026 | 14 |\n\n- one\n- two\n"
# tool calls that belong together, one row a job. NET: needs the internet; what it finds is not judged.
JOBS = {
    "pdf": [["read_document", {"path": "report.pdf"}], ["read_document", {"path": "report.pdf", "pages": "3-5"}], ["measure_office_file", {"path": "report.pdf"}]],
    "scan": [["read_document", {"path": "scan.png"}], ["read_document", {"path": "scan.pdf"}], ["read_financials", {"path": "scan.pdf"}]],
    "word": [["make_document", {"markdown": MD, "filename": "plan-{n}.docx"}], ["check_document", {"path": "plan-{n}.docx"}], ["edit_office_file", {"path": "plan-{n}.docx", "operations": [{"op": "replace_text", "find": "Revenue rose.", "replace": "Revenue rose by 40%."}]}], ["convert_document", {"path": "plan-{n}.docx", "to": "pdf"}], ["read_document", {"path": "plan-{n}.pdf"}]],
    "make pdf": [["make_pdf", {"markdown": MD, "filename": "sum-{n}.pdf"}], ["view_output", {"path": "sum-{n}.pdf"}]],
    "excel": [["excel_map", {"path": "model.xlsx"}], ["excel_trace", {"path": "model.xlsx", "cell": "Calc!C50"}], ["excel_whatif", {"path": "model.xlsx", "sets": ["Inputs!B1=0.09"], "output": "whatif-{n}.xlsx"}], ["excel_diff", {"path": "model.xlsx", "other": "model2.xlsx"}], ["recalc_and_read", {"path": "model.xlsx", "cells": ["Calc!C10"]}], ["excel_audit", {"path": "model.xlsx"}], ["check_workbook", {"path": "model.xlsx"}]],
    "excel look": [["excel_style", {"path": "model.xlsx", "output": "look-{n}.json"}], ["excel_restyle", {"path": "model2.xlsx", "style": "look-{n}.json", "output": "styled-{n}.xlsx"}], ["edit_office_file", {"path": "model2.xlsx", "in_place": False, "operations": [{"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 12}]}]],
    "deck": [["office_find", {"query": "fill a template deck"}], ["deck_profile", {"path": "deck.pptx", "output": "prof-{n}.json"}], ["deck_idmap", {"path": "deck.pptx", "slide": 1, "output": "map-{n}.png"}], ["deck_structure", {"path": "deck.pptx", "order": "1,2,2,3", "output": "part-{n}.pptx"}], ["deck_check", {"path": "part-{n}.pptx"}], ["check_deck", {"path": "deck.pptx"}], ["measure_office_file", {"path": "deck.pptx"}]],
    "library": [["deck_search", {"text": "waterfall chart", "limit": 5}], ["find_icon", {"query": "growth"}], ["slide_layouts", {"message": "Sales grew 12% in three regions"}], ["house_template", {"slides": "1,4", "output": "house-{n}.pptx"}]],
    "slides engine": [["make_deck", {"request": "Three slides on sales by month from sales.csv", "files": ["sales.csv"], "slides": 3, "brief_ok": True, "save_as": "sales-{n}.pptx"}], ["office_job_status", {"job_id": "JOB"}]],
    "data engine": [["analyze_data", {"request": "Total sales by region", "files": ["sales.csv"]}], ["office_job_status", {"job_id": "JOB"}]],
    "browser": [["browser_open", {"url": U}], ["browser_type", {"ref": "REF", "text": "10/23/2026"}], ["browser_scroll", {"direction": "down"}], ["browser_snapshot", {}], ["browser_tabs", {}], ["browser_screenshot", {}]],
    "page check": [["ui_smoke", {"url": U}], ["ui_audit", {"url": U}]],
    "code": [["shell", {"command": "python3 -c \"print(sum(range(10**6)))\"; ls"}], ["shell", {"command": "wc -l calc.py sales.csv"}]],
    "memory": [["memory_save", {"fact": "The user prefers short tables {n}."}], ["memory_view", {}], ["project_note", {"note": "Sales come from sales.csv {n}."}], ["search_chats", {"query": "sales"}], ["schedule_task", {"prompt": "Say hello", "when": "daily", "time": "09:00", "name": "t{n}"}], ["list_scheduled_tasks", {}], ["memory_forget", {"text": "short tables {n}"}]],
    "internet": [["fetch_url", {"url": "https://example.com/"}], ["web_research", {"query": "sales growth 2025"}], ["company_logo", {"company": "Siemens"}]],
}
JOBS = {k: v for k, v in JOBS.items() if k in os.environ.get("ONLY", k).split(",")}
NET = {"fetch_url", "web_research", "company_logo"}
ENGINE = {"make_deck", "analyze_data", "office_job_status"}      # built by a model: the stand-in's plan may be refused, in words

env = dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), MESHPOOL_PRINT_LAUNCH_URL="1", HOME=str(home / "user"),
           MH_BROWSER_HEADLESS="1", MH_LEARN="0", MH_ALLOW_SYSTEM_SOFFICE="1", TMPDIR=str(home / "tmp"))
(home / "tmp").mkdir()                                         # its own temporary folder: what is left in it after quitting is a leak
(home / "user").mkdir()
log = open(f"/tmp/all-tools-{PORT}.log", "w")
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(PORT), "--no-browser"], cwd=str(APP), env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
sys.path.insert(0, str(here))
for _ in range(120):
    try:
        urllib.request.urlopen(B + "/", timeout=2); break
    except Exception:
        time.sleep(0.5)
from ui_token import token
TOK, ap = token(B), psutil.Process(app.pid)


def call(p, body=None, t=120, raw=False):
    r = urllib.request.Request(B + p, data=None if body is None else json.dumps(body).encode(), headers={"X-Meshpool-Token": TOK, "Content-Type": "application/json"})
    data = urllib.request.urlopen(r, timeout=t).read()
    return data if raw else json.loads(data or b"{}")


def mem():
    out = [0, 0]
    try:
        out[0] = ap.memory_info().rss / 2**20
        for k in ap.children(recursive=True):
            try:
                out[1] += k.memory_full_info().pss / 2**20       # its own share: pages many processes share count once
            except psutil.Error:
                pass
    except psutil.Error:
        pass
    return out


call("/api/projects", {"action": "add", "path": str(proj)})
stop, lock, count = threading.Event(), threading.Lock(), iter(range(1, 10**6))
tools, turns, bad, samples = {}, [0, 0], [], []


def new_chat():
    return call("/api/agent", {"workdir": str(proj), "harness": "meshpool-work", "kind": "cowork", "mode": "bypass"})["id"]


def job(sid, name, limit=600):
    """One message that makes the job's tool calls; each call's answer is read back from the chat."""
    n = next(count)
    calls = json.loads(json.dumps(JOBS[name]).replace("{n}", str(n)))
    since = len(call(f"/api/agent/{sid}?since=0")["events"])
    call(f"/api/agent/{sid}/send", {"text": f"Job {n}, {name}. TOOLS:{json.dumps(calls)}"})
    end, v = time.time() + limit, None
    while time.time() < end and app.poll() is None:
        time.sleep(0.5)
        v = call(f"/api/agent/{sid}?since={since}")
        if v["state"] in ("idle", "error"):
            break
    evs = (v or {}).get("events") or []
    errs = [str(e.get("text"))[:200] for e in evs if e.get("type") == "error" and "deck could not be finished" not in str(e.get("text"))]     # the stand-in cannot write a deck
    got = [e for e in evs if e.get("type") == "tool_end"]
    with lock:
        turns[0 if v and v["state"] == "idle" and not errs else 1] += 1
        if errs or not v or v["state"] != "idle":
            bad.append(f"{name}: the turn ended in {v and v['state']} {errs[:1]}")
        for e in got:
            tool = str(e.get("name")).split("__")[-1]
            text = str(e.get("output") or e.get("text") or e.get("result") or "")
            t = tools.setdefault(tool, {"calls": 0, "failed": 0, "said": ""})
            t["calls"] += 1
            crash = re.search(r"Traceback \(most recent|Segmentation|internal error", text)
            if crash or e.get("ok") is False and tool not in NET | ENGINE:
                t["failed"] += 1; t["said"] = f"[{name}, job {n}] {text[:400]}"
                (Path(OUT).parent / f"job-{n}.json").write_text(json.dumps(evs, indent=1))
        if len(got) < len(calls) and not errs:
            bad.append(f"{name}: {len(got)} of {len(calls)} tools answered")
    return evs


if os.environ.get("SHOW"):                                       # one job, its events as they are
    print(json.dumps(job(new_chat(), os.environ["SHOW"]), indent=1)[:9000]); app.terminate(); mock.terminate(); sys.exit()
# ---- each job alone: what it takes
alone = {}
for name in JOBS:
    if app.poll() is not None:
        break
    peak, on = [mem()], [True]

    def watch():
        while on[0]:
            peak.append(mem()); time.sleep(0.3)
    w = threading.Thread(target=watch); w.start(); t = time.time()
    try:
        job(new_chat(), name)
    except Exception as e:  # noqa: BLE001
        bad.append(f"{name} alone: {e!r}"[:300])
    on[0] = False; w.join()
    alone[name] = {"seconds": round(time.time() - t, 1), "app_before": round(peak[0][0]), "app_peak": round(max(p[0] for p in peak)), "helpers_peak": round(max(p[1] for p in peak))}
    print(json.dumps({name: alone[name]}), flush=True)


# ---- the PDF reader: one for the whole app, not one a chat
def helpers():
    return sorted(" ".join(k.cmdline())[-60:] for k in ap.children(recursive=True))


readers = {}
if app.poll() is None:
    job(new_chat(), "pdf")
    readers = {"helpers_after_1_chat": len(helpers()), "app_mb_after_1_chat": round(mem()[0])}
    for _ in range(20):
        job(new_chat(), "pdf")
    readers |= {"helpers_after_21_chats": len(helpers()), "app_mb_after_21_chats": round(mem()[0])}
    print(json.dumps(readers), flush=True)
    if readers["helpers_after_21_chats"] > readers["helpers_after_1_chat"] + 2:
        bad.append(f"every chat that reads a PDF leaves a helper running: {readers} {helpers()}")


# ---- all of them at once
def chat(k):
    rnd, sid, i = random.Random(k), new_chat(), 0
    order = []
    while not stop.is_set() and app.poll() is None:
        order = order or rnd.sample(list(JOBS), len(JOBS))
        try:
            job(sid, order.pop())
        except Exception as e:  # noqa: BLE001
            if not stop.is_set():
                bad.append(f"chat {k}: {e!r}"[:300])
        i += 1
        if i % 6 == 0 and not stop.is_set():
            sid = new_chat()


def look():
    while not stop.is_set() and app.poll() is None:
        for nm in ("report.pdf", "deck.pptx", "memo.docx", "model.xlsx", "scan.png"):
            q = "root=" + urllib.parse.quote(str(proj)) + "&path=" + nm
            try:
                call("/api/preview?" + q)
            except Exception as e:  # noqa: BLE001
                if not stop.is_set():
                    bad.append(f"preview {nm}: {e!r}"[:200])
            time.sleep(0.2)


ts = [threading.Thread(target=chat, args=(k,), daemon=True) for k in range(CHATS)] + [threading.Thread(target=look, daemon=True) for _ in range(2)]
[t.start() for t in ts]
t0 = time.time()
while time.time() - t0 < SECS and app.poll() is None:
    time.sleep(5)
    m = mem()
    samples.append({"t": round(time.time() - t0), "app_mb": round(m[0]), "helpers_mb": round(m[1]), "turns": turns[0], "failed": turns[1]})
    if len(samples) % 6 == 0:
        print(json.dumps(samples[-1]), flush=True)
died = app.poll()
stop.set()
for t in ts:
    t.join(180)


def by_kind():
    """Memory of the helpers still running, by program, in MB."""
    out = {}
    for k in ap.children(recursive=True):
        try:
            cmd = k.cmdline()
            nm = next((c.split(".")[-1] for c in cmd if c.startswith("meshpool_harness.")), Path((cmd or ["?"])[0]).name)
            out[nm] = out.get(nm, 0) + k.memory_full_info().pss / 2**20
        except psutil.Error:
            pass
    return {k: round(v) for k, v in sorted(out.items(), key=lambda x: -x[1])}


quiet = {}
for s_ in (0, 100, 330) if died is None else ():                 # the work is over: what stays in use
    time.sleep(s_ - max(quiet, default=0))
    quiet[s_] = {"app": round(mem()[0]), **by_kind()}
    print(json.dumps({"seconds_after": s_, **quiet[s_]}), flush=True)
died = app.poll() if died is None else died
kids = ap.children(recursive=True) if died is None else []
app.terminate()
try:
    app.wait(30)
except subprocess.TimeoutExpired:
    app.kill()
_, left = psutil.wait_procs(kids, 15)
if died is not None:
    bad.append(f"the app stopped by itself (exit {died})")
bad += [f"{k}: failed {v['failed']} of {v['calls']}: {v['said']}" for k, v in tools.items() if v["failed"]]
if left:
    bad.append(f"left running after quit: {[p.pid for p in left]}")
kinds = {}
for d in (home / "tmp").iterdir():
    if d.name.startswith("meshpool-shots"):                     # pictures for the user: kept for a day
        continue
    kinds.setdefault(re.sub(r"[-_.][A-Za-z0-9_]{6,}$", "", d.name), []).append(sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.is_dir() else 0)
bad += [f"left in the temporary folder: {len(v)} of {k}, {sum(v) // 1024} KB" for k, v in kinds.items() if len(v) > 3 or sum(v) > 2**20]
third = max(1, len(samples) // 3)
res = {"alone": alone, "pdf_reader": readers, "after": quiet, "tools": tools, "turns": turns, "failures": bad, "samples": samples, "left_in_temp": {k: len(v) for k, v in kinds.items()},
       "together": {"app_first_third": statistics.median(s["app_mb"] for s in samples[:third]), "app_last_third": statistics.median(s["app_mb"] for s in samples[-third:]),
                    "app_peak": max(s["app_mb"] for s in samples), "helpers_peak": max(s["helpers_mb"] for s in samples)} if samples else {}}
json.dump(res, open(OUT, "w"), indent=1)
mock.terminate(); web.shutdown()
shutil.rmtree(home, ignore_errors=True); shutil.rmtree(proj, ignore_errors=True)
print(json.dumps({k: res[k] for k in ("tools", "turns", "together", "after", "left_in_temp", "failures")}, indent=1))
sys.exit(1 if bad else 0)
