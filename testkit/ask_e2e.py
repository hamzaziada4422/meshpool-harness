"""Drive the real app with a scripted model: what a person would get for an ask. No paid calls.
python3 testkit/ask_e2e.py PORT   (starts its own mock on PORT+1 and its own app on PORT)"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "testkit"))
PORT = int(sys.argv[1]); B = f"http://127.0.0.1:{PORT}"
W = Path(tempfile.mkdtemp(prefix="ask-e2e-")); CASES = W / "cases.json"; CASES.write_text("{}")
src = (R / "testkit" / "mock_llm.py").read_text()
a, b = src.index("def _asked_tools"), src.index("def plan(messages, tools)")
OVER = '''def _asked_tools(messages, names):
    cases = json.load(open(os.environ["ASK_CASES"]))
    at = calls = None
    for i, m in enumerate(messages):
        if m["role"] == "user":
            c = m.get("content")
            t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            for ask, cs in cases.items():
                if ask in t:
                    at, calls = i, cs
    if at is None or str(messages[0].get("content", "")).startswith("You are the INDEPENDENT"):
        return None
    done = [m for m in messages[at + 1:] if m["role"] == "tool"]
    if len(done) >= len(calls):
        return ("text", "Done.")
    name, args = calls[len(done)]
    if name == "shell" and _run(names, args["command"]):
        return _run(names, args["command"])
    full = next((n for n in names if n == name or n.endswith("__" + name)), None)
    return ("tool", full or f"mcp__meshpool-office__{name}", args)


'''
(W / "mock.py").write_text(src[:a] + OVER + src[b:])
home = W / "home"; (home / "user").mkdir(parents=True)
(home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{PORT + 1}/v1\nMESHPOOL_API_KEY=test-key-1234\n")
env = dict(os.environ, ASK_CASES=str(CASES), MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), HOME=str(home / "user"),
           MESHPOOL_PRINT_LAUNCH_URL="1", MH_BROWSER_HEADLESS="1", MH_LEARN="0", MH_ALLOW_SYSTEM_SOFFICE="1")
mock = subprocess.Popen([sys.executable, str(W / "mock.py"), str(PORT + 1), str(W / "mock.jsonl")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(PORT), "--no-browser"], cwd=str(R / "app"), env=env, stdout=open(W / "app.log", "w"), stderr=subprocess.STDOUT)
for _ in range(120):
    try:
        urllib.request.urlopen(B + "/", timeout=2); break
    except Exception:
        time.sleep(0.5)
sys.path.insert(0, str(R / "app"))
from meshpool_harness.core.filecards import each   # one card for a website stands for every file of it
from ui_token import token
TOK = token(B)


def call(p, body=None):
    r = urllib.request.Request(B + p, data=None if body is None else json.dumps(body).encode(), headers={"X-Meshpool-Token": TOK, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=300).read() or b"{}")


def run(ask, calls, limit=200):
    d = Path(tempfile.mkdtemp(prefix="case-", dir=W)); (d / "notes.txt").write_text("hi"); (d / "data.csv").write_text("a,b\n1,2\n")
    CASES.write_text(json.dumps({ask: calls}))
    call("/api/projects", {"action": "add", "path": str(d)})
    sid = call("/api/agent", {"workdir": str(d), "harness": "meshpool-work", "kind": "cowork", "mode": "bypass"})["id"]
    call(f"/api/agent/{sid}/send", {"text": ask}); time.sleep(1); end = time.time() + limit
    while time.time() < end:
        v = call(f"/api/agent/{sid}?since=0")
        if v["state"] in ("idle", "error"):
            break
        time.sleep(0.4)
    files = [p.relative_to(d) for p in d.rglob("*") if p.is_file() and p.name not in ("notes.txt", "data.csv")]
    cards = [f.get("path") or f.get("name") for e in v["events"] if e["type"] == "files" for f in each(e.get("files"))]
    return {"state": v["state"], "visible": sorted(str(p) for p in files if ".meshpool" not in p.parts),
            "hidden": sorted(p.name for p in files if "work" in p.parts), "cards": sorted(cards)}


sh = lambda c: ["shell", {"command": c}]
ASKS = [
    ("Bundle the workbook and my notes together so I can email them", [sh("python3 -c \"import openpyxl;openpyxl.Workbook().save('model.xlsx')\""), sh("zip -q bundle.zip model.xlsx notes.txt")], {"model.xlsx", "bundle.zip"}),
    ("Build me a simple calculator app", [sh("echo '<script src=app.js></script>' > index.html; echo 'x=1' > app.js; echo 'b{}' > style.css")], {"index.html", "app.js", "style.css"}),
    ("Create a calendar invite for Monday 3pm", [sh("printf 'BEGIN:VCALENDAR\\nEND:VCALENDAR\\n' > invite.ics")], {"invite.ics"}),
    ("Write a python script that renames my photos", [sh("echo 'print(1)' > rename.py")], {"rename.py"}),
    ("اعمل لي صفحة لمخبزي", [sh("mkdir -p site && cd site && echo '<img src=logo.svg><script src=app.js></script>' > index.html; echo 'x=1' > app.js; echo '<svg/>' > logo.svg")], {"site/index.html", "site/app.js", "site/logo.svg"}),
    ("Make a budget workbook and a copy I can read on my phone", [sh("printf 'import openpyxl\\nopenpyxl.Workbook().save(\"Budget.xlsx\")\\nopen(\"Budget.pdf\",\"w\").write(\"%%PDF-1.4 x\")\\n' > build.py; python3 build.py")], {"Budget.xlsx", "Budget.pdf"}),
]
bad = 0
try:
    for ask, calls, want in ASKS:
        r = run(ask, calls); lost = sorted(want - set(r["visible"])); quiet = sorted(want - set(r["cards"]))
        bad += bool(lost or quiet or r["state"] != "idle")
        print(("FAIL " if lost or quiet else "ok   ") + ask, "| hidden:", lost, "| no card:", quiet, flush=True)
finally:
    app.terminate(); mock.terminate()
print(f"{bad} of {len(ASKS)} asks fail"); sys.exit(1 if bad else 0)
