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
bash = C.find_bash()
os.environ["PATH"] = str(Path(bash).parent) + os.pathsep + os.environ["PATH"]      # the app's own sleep, a script
seen = {}
def watch(tag, over, every=0.15):
    """Every program of a command, looked at from its start: the first look, and any that is outside a job."""
    while not over.is_set():
        jobs = [j for j, _p in list(winjob._KEEP)]
        for x in procs():
            st = (injob(x[0], winjob._APP["job"]), bool([1 for j in jobs if injob(x[0], j) == 1]))
            if seen.get(x[0], (None,))[0] != st:
                seen[x[0]] = (st, x)
                if st[0] == 0 or tag == "threads" and not st[1]: say("OUT", tag, x, "app job", st[0], "own", st[1])
        time.sleep(every)
# 2. three chats' command tools at once, in this process
over = threading.Event(); w = threading.Thread(target=watch, args=("threads", over)); w.start()
def busy(n):
    ws = T.Workspace(tempfile.mkdtemp(), tempfile.mkdtemp())
    for i in range(12):
        t = time.time(); d = 0.3 + (i * 7 + n * 5) % 11 / 3
        ws.should_stop = lambda: time.time() - t > d
        ws.exec_command("for i in 1 2 3; do echo tick $i; sleep 1; done" if i % 3 == 1 else "sleep 25; echo slept")
ts = [threading.Thread(target=busy, args=(n,)) for n in range(3)]
[t.start() for t in ts]; [t.join() for t in ts]; time.sleep(2); show("threads: after all were stopped"); over.set(); w.join(); clean()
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
over = threading.Event(); w = threading.Thread(target=watch, args=("app", over)); w.start()
ids = [call("/api/agent", {"workdir": proj, "mode": "auto"})["id"] for _ in range(3)]
asks = ["long task please", "say hello and create hello.py", "make a word doc of the spend", "count slowly"]
end, sent = time.time() + 240, 0
while time.time() < end:
    for i in ids:
        if call(f"/api/agent/{i}?since=0")["state"] == "idle":
            say("send", ids.index(i), asks[sent % 4]); call(f"/api/agent/{i}/send", {"text": asks[sent % 4]}); sent += 1
    time.sleep(3)
show("app: before stop")
for i in ids: say("stop", ids.index(i), call(f"/api/agent/{i}/stop", {}).get("state"))
time.sleep(1.5); show("app: after stop"); time.sleep(3); show("app: later")
for i in ids: say("state", ids.index(i), call(f"/api/agent/{i}?since=0")["state"])
app.kill(); time.sleep(2); show("app: after it was ended"); over.set(); w.join()
clean(); mock.kill()
