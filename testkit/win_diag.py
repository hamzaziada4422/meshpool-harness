"""Temporary: which program of a stopped command gets out of its job on Windows, with the installed app's own Git."""
import ctypes, json, os, subprocess, sys, tempfile, threading, time, urllib.request
from pathlib import Path
INST = Path(sys.argv[1]).resolve(); HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(INST / "app"), str(HERE)]
os.environ["MESHPOOL_HOME"] = tempfile.mkdtemp()
import psutil
from meshpool_harness import winjob, config as C
from meshpool_harness.core import tools as T
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = ctypes.c_void_p; k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
k.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
k.CloseHandle.argtypes = [ctypes.c_void_p]
T0 = time.time()
def say(*a): print(f"{time.time()-T0:7.2f}", *a, flush=True)
def injob(pid, job):
    h = k.OpenProcess(0x1000, 0, pid); r = ctypes.c_int(-1)
    if not h: return "?"
    k.IsProcessInJob(h, job, ctypes.byref(r)); k.CloseHandle(h); return r.value
def procs():
    out = []
    for q in psutil.process_iter(["pid", "ppid", "name", "cmdline", "create_time"]):
        c = " ".join(q.info["cmdline"] or [])
        if "sleep" in c.lower() and "win_diag" not in c: out.append((q.info["pid"], q.info["ppid"], q.info["name"], round(q.info["create_time"] - T0, 2), c[-90:]))
    return sorted(out, key=lambda x: x[3])
def show(tag):
    jobs = [j for j, _p in winjob._KEEP]
    say("--", tag, "kept jobs", len(jobs))
    for x in procs(): say("   ", x, "app job", injob(x[0], winjob._APP["job"]), "any", injob(x[0], None), "own", [i for i, j in enumerate(jobs) if injob(x[0], j) == 1])
def clean():
    for x in procs():
        try: psutil.Process(x[0]).kill()
        except Exception: pass
say("bash", C.find_bash() if hasattr(C, "find_bash") else "?", "app job", winjob._APP)
orig = winjob._confine
def spy(p, *a):
    r = orig(p, *a); say("confine", p.pid, "->", r, "err", ctypes.get_last_error()); return r
winjob._confine = spy
oterm = winjob.terminate
def tspy(p, *a):
    r = oterm(p, *a); say("terminate", p.pid, "->", r); return r
winjob.terminate = tspy
# 1. the bundled bash by itself
bash = C.find_bash()
os.environ["PATH"] = str(Path(bash).parent) + os.pathsep + os.environ["PATH"]      # the app's own sleep, a script
for i in range(3):
    p = subprocess.Popen([bash, "-c", "sleep 25; echo slept"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x200 | 0x08000000 | winjob.held())
    winjob.confine(p); time.sleep(3); show(f"plain {i} running"); winjob.terminate(p); time.sleep(1); show(f"plain {i} after terminate"); clean()
# 2. the chat's command tool, stopped
ws = T.Workspace(Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp()))
for i in range(2):
    t = time.time(); ws.should_stop = lambda: time.time() - t > 4
    th = threading.Thread(target=lambda: say("tool said", str(ws.exec_command("sleep 25; echo slept"))[:200])); th.start(); time.sleep(3); show(f"tool {i} running"); th.join(); time.sleep(1); show(f"tool {i} after stop"); clean()
ws.should_stop = None
# 3. the whole app: a chat stopped, then the app closed
from ui_token import token
mock = subprocess.Popen([sys.executable, str(HERE / "mock_llm.py"), "8911", str(Path(tempfile.mkdtemp()) / "m.jsonl")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
home = Path(tempfile.mkdtemp()); proj = tempfile.mkdtemp()
(home / "meshpool.config").write_text("MESHPOOL_BASE_URL=http://127.0.0.1:8911/v1\nMESHPOOL_API_KEY=test-key-1234\n")
env = dict(os.environ, MESHPOOL_HOME=str(home), MH_LEARN="0", MH_UI_OPEN_PAGE="1")
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", "8790"], cwd=str(INST / "app"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
B = "http://127.0.0.1:8790"
for _ in range(120):
    try: urllib.request.urlopen(B + "/healthz", timeout=2); break
    except Exception: time.sleep(0.5)
tok = token(B)
def call(path, body=None):
    r = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Meshpool-Token": tok, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())
for how in ("stop", "stop", "close"):
    aid = call("/api/agent", {"workdir": proj, "mode": "auto"})["id"]
    call(f"/api/agent/{aid}/send", {"text": "long task please"})
    for _ in range(60):
        if procs(): break
        time.sleep(0.5)
    time.sleep(2); show(f"app, {how}: running")
    if how == "stop":
        say("stop:", str(call(f"/api/agent/{aid}/stop", {}))[:200]); time.sleep(2); show("app: after stop")
        v = call(f"/api/agent/{aid}?since=0"); say("state", v["state"], [str(e.get("text") or e.get("name") or e["type"])[:80] for e in v["events"]][-6:]); clean()
    else:
        app.kill(); time.sleep(2); show("app: after it was ended")
clean(); mock.kill()
