"""meshpool killed (SIGKILL) again and again in the middle of work, and started again. Mock model, no paid calls.

    python testkit/kill_check.py ROUNDS PORT MOCK_PORT [SEED]

Each round opens two chats, sends up to four of the open chats a request (a reply, a streamed reply, a slow answer, a
25 s command, a command that prints slowly), asks for a preview of a new Word file, kills the app at a random moment
within 2.5 s and starts it on the same data folder. Pass: every chat that got a message is listed and opens, is idle,
shows each message once and in order, and no program of the killed app still runs a few seconds later.
Exit code 1 with what was wrong."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import docx
import psutil

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ui_token import token  # noqa: E402

ROUNDS, PORT, MOCK = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
random.seed(int(sys.argv[4]) if len(sys.argv) > 4 else 1)
B = f"http://127.0.0.1:{PORT}"
ASKS = ["say hello", "markdown demo", "count slowly", "long task please", "think slowly", "think out loud"]
tmp = Path(tempfile.mkdtemp(prefix="kill-check-"))
home, proj = tmp / "home", tmp / "proj"
home.mkdir()
proj.mkdir()
(home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{MOCK}/v1\nMESHPOOL_API_KEY=test-key-1234\n")
env = {k: v for k, v in os.environ.items() if not re.match(r"(CLAUDE|ANTHROPIC|OPENAI|AWS|GH|GITHUB|GOOGLE)_", k)}
env.update(MESHPOOL_HOME=str(home), HOME=str(home / "user"), MH_UI_OPEN_PAGE="1", MH_BROWSER_HEADLESS="1", MH_LEARN="0")
TOK = [""]


def start():
    p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(PORT), "--no-browser"],
                         cwd=HERE.parent / "app", env=env, stdout=open(tmp / "app.log", "a"), stderr=subprocess.STDOUT,
                         start_new_session=True)
    for _ in range(120):
        try:
            urllib.request.urlopen(B + "/", timeout=2)
            break
        except OSError:
            time.sleep(0.25)
    TOK[0] = token(B)
    return p


def call(path, body=None):
    r = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(),
                               headers={"X-Meshpool-Token": TOK[0], "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read() or b"{}")


def programs(but=0):
    out = []
    for p in psutil.process_iter(["pid", "cmdline", "environ"]):
        if (p.info["environ"] or {}).get("MESHPOOL_HOME") == str(home) and p.pid != but:
            out.append(" ".join(p.info["cmdline"] or [])[-90:])
    return out


bad, sent = [], {}
mock = subprocess.Popen([sys.executable, str(HERE / "mock_llm.py"), MOCK, str(tmp / "mock.jsonl")],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
app = start()
try:
    call("/api/projects", {"action": "add", "path": str(proj)})
    for n in range(ROUNDS):
        for _ in range(2):
            sent[call("/api/agent", {"workdir": str(proj), "harness": "meshpool-work", "kind": "cowork",
                                     "mode": "auto"})["id"]] = []
        for sid in random.sample(list(sent), min(4, len(sent))):
            sent[sid].append(f"{random.choice(ASKS)} #{n}")
            call(f"/api/agent/{sid}/send", {"text": sent[sid][-1]})
        d = docx.Document()
        for k in range(40):
            d.add_paragraph(f"Paragraph {n} {k} " * 20)
        d.save(proj / f"d{n}.docx")
        call("/api/preview?root=" + urllib.parse.quote(str(proj)) + f"&path=d{n}.docx")
        time.sleep(random.random() * 2.5)
        before = {p.pid for p in psutil.process_iter(["environ"])
                  if (p.info["environ"] or {}).get("MESHPOOL_HOME") == str(home)}
        app.kill()
        app.wait()
        app = start()
        listed = {s["id"] for s in call("/api/agent")["sessions"]}
        for sid, texts in sent.items():
            if texts and sid not in listed:
                bad.append(f"round {n}: {sid} is not in the list")
            try:
                v = call(f"/api/agent/{sid}?since=0")
                for _ in range(40):
                    if v["state"] == "idle":
                        break
                    time.sleep(0.25)
                    v = call(f"/api/agent/{sid}?since=0")
            except OSError as e:
                bad.append(f"round {n}: {sid} does not open: {e}")
                continue
            got = [e.get("text", "") for e in v["events"] if e["type"] == "user"]
            if v["state"] != "idle" or got != texts:
                bad.append(f"round {n}: {sid} is {v['state']}, shows {got}, was sent {texts}")
        end = time.time() + 8
        left = before
        while left and time.time() < end:
            left = {p for p in left if psutil.pid_exists(p) and psutil.Process(p).status() != "zombie"}
            time.sleep(0.2)
        for p in left:                    # the LibreOffice every process shares is taken over, or ends itself when idle
            line = " ".join(psutil.Process(p).cmdline())
            if not re.search(r"soffice|oosplash|lo_shared|launcher=", line):
                bad.append(f"round {n}: still running: {line[-90:]}")
        print(f"round {n + 1}: {len(sent)} chats, {len(bad)} problems", flush=True)
finally:
    app.terminate()
    try:
        app.wait(30)
    except subprocess.TimeoutExpired:
        app.kill()
    time.sleep(1)
    bad += [f"left after quit: {x}" for x in programs()]
    mock.terminate()
    shutil.rmtree(tmp, ignore_errors=True)
print("\n".join(bad) or "PASS")
sys.exit(1 if bad else 0)
