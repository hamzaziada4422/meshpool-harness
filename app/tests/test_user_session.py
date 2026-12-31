"""testkit/user_session.py and testkit/by_hand.py: one agent is the person at the computer. Most of it is tried on a small
stand-in for the app whose window misbehaves on purpose (a line moves by itself, nothing moves for a while); the last test
runs the real app with the scripted model. Skipped where no Chromium starts."""
import base64
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "testkit"
sys.path.insert(0, str(KIT))
try:
    import by_hand as BH
    import user_session as US
    from ui_token import token
finally:
    sys.path.remove(str(KIT))

needs_window = pytest.mark.skipif(not US.chromium() or not importlib.util.find_spec("playwright") or not Path("/proc").exists(), reason="no Chromium here")
needs_office = pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftoppm"), reason="no LibreOffice here")

STAND_IN = r'''
import json, os, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
OUT = os.environ["MESHPOOL_HOME"]
KEPT = OUT + "/kept.json"                                      # over night the words stay and the inner steps don't
S = {"state": "idle", "events": json.load(open(KEPT)) if os.path.exists(KEPT) else []}
def words():
    return [e for e in S["events"] if e["type"] != "step"]
def event(kind, text):
    S["events"] += [{"type": kind, "text": text}] + [{"type": "step", "text": "x"}] * 3
    json.dump(words(), open(KEPT, "w"))
PAGE = """<!doctype html><title>meshpool</title><script>window.MP = {token: "abc"};</script><style>body{margin:0;font:16px Arial}#c{position:absolute;left:300px;top:0;width:900px;height:700px;overflow-y:auto;overflow-anchor:none}
p{margin:0;height:40px} button{position:absolute;left:20px;width:200px;height:30px}#in{position:absolute;left:300px;top:760px;width:700px;height:60px}</style>
<div id=c></div><textarea id=in aria-label="Message"></textarea><input type=file id=f multiple hidden><div role=status id=st style="position:absolute;top:850px;left:300px"></div>
<script>const c = document.getElementById('c'), st = document.getElementById('st'); let n = 0;
const row = t => { const p = document.createElement('p'); p.textContent = t; return p; };
for (let i = 1; i <= 120; i++) c.append(row('Line number ' + i + ' of the long answer that is being read'));
const b = (y, name, f) => { const e = document.createElement('button'); e.style.top = y + 'px'; e.textContent = name; e.onclick = f; document.body.append(e); };
const act = (a, x) => fetch('/act/' + a, {method: 'POST', body: x || ''});
b(20, 'Push down later', () => setTimeout(() => c.prepend(row('A step opened above')), 1500));
b(60, 'Work in silence', () => act('work'));
b(100, 'Work with a sign', () => { act('work'); setInterval(() => { st.textContent = 'Working ' + (++n); }, 1000); });
b(140, 'Save', () => { const a = document.createElement('a'); a.href = '/note.txt'; a.download = 'note.txt'; a.click(); });
b(180, 'Files', () => document.getElementById('f').click());
b(220, 'Folder', () => act('folder').then(r => r.text()).then(t => st.textContent = 'folder ' + t));
b(260, 'Open in Word', () => act('word'));
b(300, 'Sign in', () => act('page'));
b(340, 'Follow the end', () => { c.scrollTop = c.scrollHeight; let k = 0; const t = setInterval(() => { c.append(row('Newest line ' + ++k)); c.scrollTop = c.scrollHeight; if (k > 6) clearInterval(t); }, 400); });
b(380, 'Fight the wheel', () => c.addEventListener('scroll', () => setTimeout(() => { c.scrollTop = 0; }, 400), {once: true}));
b(460, 'An answer that is being written', () => { c.scrollTop = c.scrollHeight; let k = 0, end = true; c.addEventListener('wheel', () => { end = false; }); const t = setInterval(() => { c.append(row('Written line ' + ++k + ' of the answer')); if (end) c.scrollTop = c.scrollHeight; if (k > 300) clearInterval(t); }, 60); });
b(420, 'Copy', () => navigator.clipboard.writeText('Total 41,250'));
document.getElementById('f').onchange = e => st.textContent = 'got ' + [...e.target.files].map(f => f.name).join(', ');
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => { e.preventDefault(); st.textContent = 'dropped ' + [...e.dataTransfer.files].map(f => f.name).join(', '); });
document.getElementById('in').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); act('say', e.target.value); e.target.value = ''; } };
</script>"""
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, b, kind="text/html; charset=utf-8", code=200):
        b = b.encode() if isinstance(b, str) else json.dumps(b).encode()
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/": return self.out(PAGE)
        if p == "/note.txt": return self.out("hello from the app", "application/octet-stream")
        if p == "/api/agent": return self.out({"sessions": [{"id": "a1", "state": S["state"], "updated": len(S["events"]), "workdir": OUT + "/chat"}]}, "application/json")
        if p.startswith("/api/agent/"):
            k = int(self.path.split("since=")[1]); return self.out({"events": S["events"][k:], "total": len(S["events"]), "state": S["state"]}, "application/json")
        self.out("", code=404)
    def do_POST(self):
        a, x = self.path.split("/")[-1], self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        got = ""
        if a == "work": S["state"] = "working"
        if a == "word": subprocess.Popen(["xdg-open", OUT + "/chat/memo.docx"])
        if a == "page": webbrowser.open(os.environ["MH_SIGNIN_AUTHORIZE_URL"] + "?x=1")
        if a == "folder": got = subprocess.run(["zenity", "--file-selection", "--directory"], capture_output=True, text=True).stdout.strip()
        if a == "say":
            S["state"] = "working"; event("user", x)
            os.makedirs(OUT + "/chat", exist_ok=True)
            def later():
                time.sleep(2); n = len(words()); open(OUT + "/chat/answer %d.csv" % n, "w").write("a,b\n1,%d\n" % n); event("assistant", "Done: " + x); S["state"] = "idle"
            threading.Thread(target=later).start()
        self.out(got, "text/plain")
port = int(sys.argv[sys.argv.index("--port") + 1])
json.dump({k: v for k, v in os.environ.items()}, open(OUT + "/env.json", "w"))
helper = subprocess.Popen(["sleep", "600"], start_new_session=True)
s = ThreadingHTTPServer(("127.0.0.1", port), H)
print(f"Address: http://127.0.0.1:{port}/", flush=True)
s.serve_forever()
'''


def four_ports() -> int:
    for base in range(31000 + os.getpid() % 900 * 10, 60000, 10):
        try:
            for p in range(base, base + 4):
                with socket.socket() as s:
                    s.bind(("127.0.0.1", p))
            return base
        except OSError:
            continue
    raise RuntimeError("no ports")


def cli(*a, code=0, timeout=180):
    r = subprocess.run([sys.executable, str(KIT / "user_session.py"), *map(str, a)], capture_output=True, text=True, timeout=timeout)
    assert r.returncode == code, r.stdout + r.stderr
    return r.stdout


def rows(out, name):
    return US.rows(out / "log" / f"{name}.jsonl")


@pytest.fixture
def user(tmp_path):
    u = tmp_path / "users" / "nour"
    (u / "files" / "March").mkdir(parents=True)
    (u / "files" / "ledger.csv").write_text("a,b\n1,2\n")
    (u / "files" / "March" / "mail.txt").write_text("Dear Nour, the total is 41,250.")
    return u


@pytest.fixture
def stand_in(tmp_path):
    app = tmp_path / "other" / "app" / "meshpool_harness"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (app / "__main__.py").write_text(STAND_IN)
    return tmp_path / "other"


@pytest.fixture
def desk(tmp_path, user, stand_in):
    """A started session on the stand-in. Whatever a test does, nothing of it is left behind."""
    out, port = tmp_path / "out", four_ports()

    def go(setup=None):
        (user / "setup.json").write_text(json.dumps(setup or {}))
        print(cli("start", user, "--port", port, "--out", out, "--app", stand_in, "--model-url", "http://127.0.0.1:9/v1"))
        return out
    yield go
    if out.exists():
        pids = US.ours(out)
        subprocess.run([sys.executable, str(KIT / "user_session.py"), "stop", str(out)], capture_output=True, timeout=120)
        for p in US.ours(out):
            os.kill(p, signal.SIGKILL)
        assert pids is not None


def pic(said):
    return Path(re.search(r"Picture: (.+)", said)[1])


# -------------------------------------------------------------------------------------------------------- without a window
def test_a_model_that_is_not_on_this_computer_is_refused(tmp_path, user):
    said = cli("start", user, "--port", 30100, "--out", tmp_path / "o", "--model-url", "https://llm.example.com/v1", code=2)
    assert "nothing is paid" in said and not (tmp_path / "o").exists()


def test_the_app_gets_no_key_and_no_way_out(tmp_path, monkeypatch):
    for k in ("MESHPOOL_API_KEY", "ANTHROPIC_API_KEY", "HTTPS_PROXY"):
        monkeypatch.setenv(k, "http://real.example.com")
    env = US.app_env(tmp_path, 30100, {})
    assert "MESHPOOL_API_KEY" not in env and "ANTHROPIC_API_KEY" not in env
    assert env["HTTPS_PROXY"] == env["http_proxy"] == "http://127.0.0.1:9"
    assert env["HOME"] == str(tmp_path / "computer")


@pytest.mark.parametrize("by", [600, -600, 37, 1, -2500, 5000])
@pytest.mark.parametrize("kind", ["wheel", "trackpad"])
def test_the_small_steps_of_a_turn_add_up(by, kind):
    got = US.steps(by, kind)
    assert sum(got) == by and all((x > 0) == (by > 0) for x in got)
    assert max(map(abs, got)) <= (100 if kind == "wheel" else 330)
    assert kind == "wheel" or abs(by) < 100 or min(map(abs, got)) <= 12          # a trackpad runs out slowly


def test_an_answer_is_written_out_word_by_word(tmp_path):
    """The agent hands its answer over in one piece. The person has to be able to read and scroll while it is written."""
    import threading
    import urllib.request
    sys.path.insert(0, str(KIT))
    import agent_model as AM
    srv = AM.Server(0, tmp_path)
    srv.RequestHandlerClass = type("P", (US.Paced, srv.RequestHandlerClass), {})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        body = {"model": "m", "stream": True, "messages": [{"role": "user", "content": "hi"}]}

        def agent():
            while not (tmp_path / "0001" / "state.json").exists():
                time.sleep(.05)
            AM.write(tmp_path / "0001" / "answer.json", {"text": "word " * 70})
        threading.Thread(target=agent, daemon=True).start()
        t, n = time.time(), 0
        for line in urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=30):
            n += b"word" in line
        assert n == 70 and 1.5 < time.time() - t < 12
    finally:
        srv.shutdown()


# ------------------------------------------------------------------------------------------------------------ with a window
@needs_window
def test_each_of_the_three_agents_is_told_only_its_own_part(desk, user):
    (user / "user.md").write_text("Nour, bookkeeper.")
    (user / "truth.md").write_text("The total is wrong.")
    out = desk()
    said = {n: (out / "agents" / f"{n}.txt").read_text() for n in ("user", "model", "reader")}
    assert all("DIR" not in t and str(out) in t for t in said.values())
    person = said["user"] + (out / "user/how_to_play.md").read_text()
    assert (out / "user/user.md").read_text() == "Nour, bookkeeper." and "out of 10" not in person and "truth" not in person and "marks.md" not in person
    writer = said["model"] + (out / "desk/how_to_answer.md").read_text()
    code = (out / "desk/calls.pyc").read_bytes()
    assert not re.search(r"\btest|\bagent|testkit|\buser_session", writer.replace(str(out), "")) and b"tests the app" not in code and b"real model" not in code
    assert "session" not in said["reader"].replace(str(out), "")
    # and their commands work
    got = subprocess.run([str(out / "user/pc"), "scroll", "-10", "--at", "700", "300"], capture_output=True, text=True, timeout=180)
    assert got.returncode == 0 and pic(got.stdout).parent == out / "user"
    got = subprocess.run([str(out / "desk/calls"), "next", "--wait", "0"], capture_output=True, text=True, timeout=60)
    assert got.returncode == 1 and "Nothing is waiting" in got.stdout


@needs_window
def test_mouse_keys_files_and_the_programs_of_the_computer(desk):
    out = desk()
    said = cli("look", out)
    assert pic(said).read_bytes()[:4] == b"\x89PNG" and "button" not in said and len(said.splitlines()) == 1
    assert "Documents/March/mail.txt" in cli("files", out)
    assert "41,250" in cli("open", out, "mail.txt")
    # files: through the window of the computer, and dropped
    assert "asks which files" in cli("click", out, 60, 195)
    cli("attach", out, "ledger.csv", "mail.txt")
    cli("attach", out, "ledger.csv", "--at", 600, 300)
    # a folder
    assert "asks which folder" in cli("click", out, 60, 235)
    assert "There are: " in cli("choose", out, "Nowhere", code=1)
    cli("choose", out, "Documents/March")
    # a page of the web browser, and back
    assert "web browser" in cli("click", out, 60, 315)
    assert "2. web browser (in front)" in cli("windows", out)
    cli("shut", out)
    # a file that comes down
    assert "Downloads/note.txt" in cli("click", out, 60, 155)
    assert "hello from the app" in cli("open", out, "note.txt")
    assert "41,250" not in cli("mail", out)
    cli("click", out, 60, 435)
    cli("mail", out)
    assert "Total 41,250" in next((out / "log").glob("*-mail.html")).read_text() or "Total 41,250" in sorted((out / "log").glob("*-mail.html"))[-1].read_text()
    # the person may not go off the screen or use a file that is not there
    assert "outside" in cli("click", out, 5000, 10, code=1)
    assert "There is no file" in cli("attach", out, "budget.xlsx", code=1)
    assert rows(out, "tool") == []
    env = json.loads((out / "home" / "env.json").read_text())
    assert env["HTTPS_PROXY"].endswith(":9") and "MESHPOOL_API_KEY" not in env


@needs_window
def test_messages_files_after_each_notes_next_day_and_marks(desk):
    out = desk()
    cli("click", out, 500, 780)
    cli("type", out, "first line\nsecond line")
    cli("press", out, "Enter")
    cli("wait", out, "--most", 6)
    cli("note", out, "I don't know if it is done")
    cli("click", out, 500, 780)
    cli("paste", out, "and again")
    cli("press", out, "Enter")
    time.sleep(6)
    msgs = rows(out, "messages")
    assert [m["text"] for m in msgs if m["who"] == "person"] == ["first line\nsecond line", "and again"]
    assert (out / "log/files/1/answer 1.csv").exists() and not (out / "log/files/1/answer 3.csv").exists()
    assert (out / "log/files/2/answer 3.csv").exists()
    note = rows(out, "notes")[0]
    assert note["words"] == "I don't know if it is done" and (out / note["picture"]).exists() and note["at"]
    before = US.ours(out)
    morning = cli("tomorrow", out)
    assert "Day 2" in morning and "web browser" not in morning      # one window is open, and it is meshpool
    assert re.findall(r"^\d\. (.*)$", cli("windows", out), re.M) == ["meshpool (in front)"]
    assert "Documents/ledger.csv" in cli("files", out)
    cli("click", out, 500, 780)
    cli("paste", out, "good morning")
    cli("press", out, "Enter")
    time.sleep(6)
    assert [(m["day"], m["n"], m["text"]) for m in rows(out, "messages")][4:] == [(2, 3, "good morning"), (2, 3, "Done: good morning")]
    assert (out / "log/files/3/answer 5.csv").exists()
    asked = cli("end", out, code=1)                            # the scale is told at the end, not before
    assert "out of 10" in asked and US.ours(out) != []
    cli("end", out, "--finished", "partly", "--send", "changes", "--tomorrow", "no", "--mark", "6.5", "--why", "too slow", "--files", "answer 3.csv")
    marks = json.loads((out / "log/marks.json").read_text())
    assert (marks["finished"], marks["mark"], marks["days"]) == ("partly", 6.5, 2)
    assert len(before) > 4 and US.ours(out) == []
    assert "over" in cli("look", out, code=3)
    cli("read", out, timeout=600)                              # draws the files, so it waits for its place among the heavy jobs
    assert (out / "read/files/answer 3.csv").exists() and "and again" in (out / "read/asked.md").read_text()
    assert "I don't know" not in (out / "read/asked.md").read_text()
    page = (out / "read/marks.md").read_text()
    assert "Right" in page and "Mark out of 10" not in page


@needs_window
def test_a_line_that_moves_by_itself_is_on_record_and_one_moved_by_the_person_is_not(desk):
    out = desk()
    cli("scroll", out, 800, "--at", 700, 300)
    cli("scroll", out, -200)
    cli("wait", out, "--most", 3)
    assert rows(out, "moved") == []
    said = cli("click", out, 60, 35)                          # a step opens above the line that is being read, 1.5 seconds later
    cli("wait", out, "--most", 4)
    got = rows(out, "moved")
    assert [(r["cause"], r["moved"]) for r in got] == [("by itself", 40)] and "Line number" in got[0]["line"] and got[0]["reading"]
    assert (out / "log" / got[0]["before"]).exists() and (out / "log" / got[0]["after"]).exists()
    assert "moved" not in said and "itself" not in said      # the person is not told


@needs_window
def test_a_page_that_fights_the_wheel_is_on_record(desk):
    out = desk({"wheel": "wheel"})
    cli("scroll", out, 1000, "--at", 700, 300)
    assert rows(out, "moved") == []
    cli("click", out, 60, 395)
    cli("scroll", out, 300, "--at", 700, 300)
    assert any(abs(r.get("off_by") or r["moved"]) > 100 for r in rows(out, "moved"))


@needs_window
def test_scrolling_up_in_an_answer_that_is_being_written_is_not_on_record(desk):
    out = desk()                                             # until the wheel turns the chat goes on following its end: that is no fault
    cli("click", out, 60, 475)
    cli("scroll", out, -250, "--at", 700, 300)
    assert [(r["off_by"], r["longer_by"], r["part"]) for r in rows(out, "moved") if r["cause"].startswith("while scrolling")] == []


@needs_window
def test_the_newest_line_may_push_the_others_up_at_the_end_of_a_chat(desk):
    out = desk()
    cli("click", out, 60, 355)
    cli("wait", out, "--most", 6, "--settled")
    assert [r for r in rows(out, "moved") if r["cause"] == "by itself"] == []


@needs_window
def test_a_wait_with_nothing_moving_is_on_record_and_one_with_a_sign_is_not(desk):
    out = desk()
    cli("click", out, 60, 115)
    said = cli("wait", out, "--most", 14)
    assert "Nothing moved at all" not in said
    assert rows(out, "waits") == []
    cli("stop", out)
    assert rows(out, "waits") == []


@needs_window
def test_silence_at_work_is_on_record(desk):
    out = desk()
    cli("click", out, 60, 75)
    said = cli("wait", out, "--most", 14)
    assert "Nothing moved at all" in said and re.search(r"For 1\d of them", said)
    cli("stop", out)
    got = rows(out, "waits")
    assert len(got) == 1 and got[0]["seconds"] > 11 and (out / "log" / got[0]["picture"]).exists()


@needs_window
def test_keyboard_only_and_a_person_who_does_not_see_the_screen(desk):
    out = desk({"hands": "reader"})
    assert "does not use a mouse" in cli("click", out, 60, 35, code=1)
    said = cli("press", out, "Tab")                           # the chat itself: it scrolls, so it takes the focus
    assert "You are on: Line number 1 " in said and len(said) < 300 and "Picture" not in said
    assert "You are on: Message textbox" in cli("press", out, "Tab")
    heard = cli("hear", out, "--all", "--from", "100")
    n = re.search(r"^(\d+)\. Work with a sign button", heard, re.M)[1]
    cli("go", out, n)
    heard = cli("wait", out, "--most", 3)                     # what is announced is spoken once, by whichever comes first
    assert "Announced: Working" in heard + cli("hear", out)


def test_a_person_who_opens_a_file_never_queues_and_the_watch_leaves_the_tools_own_time_out(tmp_path, monkeypatch):
    f = tmp_path / "ledger.csv"
    f.write_text("a,b\n1,2\n")
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(US.subprocess, "Popen", lambda args, **kw: started.append(args) or real(["echo", '{"pages": []}'], **kw))
    US.pictures(f, tmp_path / "box")
    US.by_hand("cell", f, "A1", "2")
    out = tmp_path / "session"                                        # the reader's folder: the same, one file after the other
    (out / "log" / "files" / "1").mkdir(parents=True)
    for n in ("a.csv", "b.csv"):
        (out / "log" / "files" / "1" / n).write_text("x\n")
    (out / "session.json").write_text('{"state": "closed", "user": "nobody"}')
    assert US.read(out) == 0
    assert [Path(a[a.index("draw") + 1]).name for a in started if "draw" in a] == ["ledger.csv", "a.csv", "b.csv"]
    assert not any("heavy.sh" in str(x) for a in started for x in a)
    s = US.Session.__new__(US.Session)
    s.t0 = 1000.0
    monkeypatch.setattr(US, "TOOK", [(1060.0, 1060.0 + 600 + US.OPENS_S), (1700.0, 1702.0)])
    assert (s.minutes(1060.0), s.minutes(1000.0 + 1200)) == (1.0, 10.0)


TARGETS = r"""<!doctype html><title>t</title><style>body{margin:0;height:100vh;overflow:hidden}b{position:fixed;width:12px;height:12px}
.box{position:fixed;overflow-y:auto;overscroll-behavior:contain;width:40px;height:40px;background:#0ff}.box i{display:block;height:900px}</style>
<b style="left:3px;top:3px;background:#f00" id=a></b><b style="right:4px;top:5px;background:#0f0" id=b></b><b style="left:47%;top:52%;background:#00f" id=c></b>
<b style="left:6px;bottom:4px;background:#f0f" id=d></b><b style="right:4px;bottom:4px;background:#ff0" id=e></b><div class=box style="left:70%;top:75%"><i></i></div>
<script>window.hits = []; for (const n of ['click', 'dblclick', 'contextmenu', 'mousedown', 'mouseup']) addEventListener(n, e => { e.preventDefault(); hits.push(n + ' ' + (e.target.id || '-')); }, true);</script>"""
COLOURS = {"a": (255, 0, 0), "b": (0, 255, 0), "c": (0, 0, 255), "d": (255, 0, 255), "e": (255, 255, 0), "box": (0, 255, 255)}


@needs_window
@pytest.mark.parametrize("zoom", [1, 1.1, 1.25, 1.4, 1.5])
def test_where_a_person_clicks_is_where_they_see_it(tmp_path, user, zoom):
    """Places are read off the picture and nothing else, at every zoom, in meshpool's window and in the web browser's."""
    import argparse
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import numpy as np
    from PIL import Image

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(TARGETS.encode())

        def log_message(self, *a):
            pass

    (user / "setup.json").write_text(json.dumps({"size": [1366, 768], "zoom": zoom, "wheel": "wheel"}))
    s = US.Session(argparse.Namespace(out=tmp_path / "out", port=1, user=user, app=None, model_url="none"))
    for d in (s.user, s.log / "moved"):
        d.mkdir(parents=True)
    web = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    s.base = f"http://127.0.0.1:{web.server_port}"

    def seen():
        im = np.asarray(Image.open(s.picture()).convert("RGB")).astype(int)
        assert im.shape[:2] == (768, 1366)                            # the picture is the screen, point for point
        at = {}
        for n, rgb in COLOURS.items():
            ys, xs = np.nonzero(np.abs(im - rgb).sum(axis=2) < 30)
            at[n] = (float(np.median(xs)), float(np.median(ys)))
        return at

    try:
        s.open_window()
        for window in ("meshpool", "web browser"):
            if window == "web browser":
                s.main.evaluate("() => { window.open('/again'); }")
                s.main.wait_for_timeout(800)
                assert s.front is not s.main
            hits = lambda: s.front.evaluate("() => hits.splice(0)")  # noqa: B023, E731
            at = seen()
            for n in "abcde":
                x, y = at[n]
                s.do_click({"x": x, "y": y})
                assert hits() == [f"mousedown {n}", f"mouseup {n}", f"click {n}"], (window, n)
            x, y = at["c"]
            s.do_double({"x": x, "y": y})
            assert hits()[-1] == "dblclick c"
            s.do_right({"x": x, "y": y})
            assert "contextmenu c" in hits()
            s.do_drag({"x": at["a"][0], "y": at["a"][1], "x2": at["e"][0], "y2": at["e"][1]})
            assert {"mousedown a", "mouseup e"} <= set(hits())
            s.do_scroll({"by": 200, "at": at["box"]})
            assert s.front.evaluate("() => document.querySelector('.box').scrollTop") > 50
    finally:
        web.shutdown()
        s.browser.close()
        s.pw.stop()


def test_a_page_that_is_just_changing_is_looked_at_again(monkeypatch):
    """A click that leads to another site: for a moment Chromium has no page to take a picture of."""
    class Window:
        def __init__(self):
            self.asked = 0

        def wait_for_timeout(self, ms):
            pass

        def send(self, *a):
            self.asked += 1
            if self.asked < 4:
                raise RuntimeError("Protocol error (Page.captureScreenshot): Not attached to an active page")
            return {"data": base64.b64encode(b"picture").decode()}

    s, w = US.Session.__new__(US.Session), Window()
    s.cdp, s.front, s.main, s.size, s.zoom = {}, w, w, (1366, 768), 1
    s.ctx = type("Ctx", (), {"new_cdp_session": lambda self, pg: w})()
    monkeypatch.setattr(US.Session, "exact", lambda self, b, kind: b, raising=False)
    assert s.shot() == b"picture"


def test_the_record_of_a_jump_names_a_picture_that_is_there(tmp_path):
    s = US.Session.__new__(US.Session)
    s.log, s.day, s.busy, s.prev_jpg = tmp_path, 1, True, None        # the person has just done something: no look at the window yet
    (tmp_path / "moved").mkdir()
    (tmp_path / "0001.png").write_bytes(b"the last picture the person saw")
    s.record_move("by itself", {"moved": 40, "pic": str(tmp_path / "0001.png")}, b"now")
    s.record_move("by itself", {"moved": 40, "pic": ""}, b"now")
    one, two = US.rows(tmp_path / "moved.jsonl")
    assert (tmp_path / one["before"]).read_bytes() == b"the last picture the person saw" and (tmp_path / one["after"]).exists()
    assert two["before"] is None and (tmp_path / two["after"]).exists()


@needs_window
def test_killed_hard_the_app_does_not_live_on(desk):
    out = desk()
    os.kill(json.loads((out / "session.json").read_text())["pid"], signal.SIGKILL)
    kept = US.ours(out)
    end = time.time() + 15
    while time.time() < end and any("meshpool_harness" in Path(f"/proc/{p}/cmdline").read_text() for p in US.ours(out) if Path(f"/proc/{p}").exists()):
        time.sleep(0.3)
    assert not [p for p in US.ours(out) if b"meshpool_harness" in Path(f"/proc/{p}/cmdline").read_bytes()]
    assert "Processes left: 0" in cli("stop", out) and kept and US.ours(out) == []


# -------------------------------------------------------------------------------------------------- files changed by hand
def book(p):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font
    wb = Workbook()
    a, b = wb.active, wb.create_sheet("Out put")
    a.title = "Inputs"
    a["A1"], a["B1"], a["A2"], a["B2"], a["B3"] = "Rate", 0.09, "Loan", 1000, "=B1*B2"
    a["B1"].number_format, a["B1"].font = "0.0%", Font(color="0000FF")
    b["A1"], b["B1"] = "=IF(Inputs!B3>95,\"over\",\"fine\")", "=Inputs!B3*2"
    a.print_area = "A1:A1"
    c = BarChart()
    c.add_data(Reference(b, min_col=2, min_row=1))
    b.add_chart(c, "D4")
    wb.create_sheet("Hidden").sheet_state = "hidden"
    wb.save(p)


@needs_office
def test_a_cell_typed_over_works_the_book_out_again_and_keeps_the_rest(tmp_path):
    from openpyxl import load_workbook
    p = tmp_path / "m.xlsx"
    book(p)
    assert BH.set_cell(p, "Inputs!B1", "10%") == "0.09"
    v, f = load_workbook(p, data_only=True), load_workbook(p)
    assert (v["Inputs"]["B1"].value, v["Inputs"]["B3"].value, v["Out put"]["A1"].value, v["Out put"]["B1"].value) == (0.1, 100, "over", 200)
    assert f["Out put"]["B1"].value == "=Inputs!B3*2" and f["Inputs"]["B1"].number_format == "0.0%" and f["Inputs"]["B1"].font.color.rgb == "000000FF"
    assert len(f["Out put"]._charts) == 1 and f["Hidden"].sheet_state == "hidden"
    BH.set_cell(p, "'Out put'!A9", "checked by me")
    assert load_workbook(p, data_only=True)["Out put"]["A9"].value == "checked by me"
    with pytest.raises(ValueError, match="There is no sheet"):
        BH.set_cell(p, "Nope!A1", "1")


@needs_office
def test_a_book_is_drawn_as_screens_of_its_sheets(tmp_path):
    p = tmp_path / "m.xlsx"
    book(p)
    got = BH.draw(p, tmp_path / "o")
    assert got["sheets"] == ["Inputs", "Out put"] and [g["on"] for g in got["pages"]] == ["Inputs", "Out put"]      # its print area does not count
    (tmp_path / "bad.xlsx").write_bytes(b"not a workbook")
    with pytest.raises(ValueError):
        BH.draw(tmp_path / "bad.xlsx", tmp_path / "b")


def test_words_in_a_memo_and_on_a_slide(tmp_path):
    from docx import Document
    from pptx import Presentation
    d = Document()
    p = d.add_paragraph("We advise to ")
    p.add_run("lend 40").bold = True
    p.add_run(" million.")
    d.add_table(1, 1).cell(0, 0).text = "In a table"
    d.save(tmp_path / "m.docx")
    BH.set_words(tmp_path / "m.docx", "to lend 40 million", "to lend 35 million")
    BH.set_words(tmp_path / "m.docx", "In a table", "Changed")
    BH.add_after(tmp_path / "m.docx", "35 million", "Only if the bank agrees.")
    d = Document(tmp_path / "m.docx")
    assert [p.text for p in d.paragraphs][:2] == ["We advise to lend 35 million.", "Only if the bank agrees."] and d.tables[0].cell(0, 0).text == "Changed"
    BH.cut(tmp_path / "m.docx", "Only if")
    assert len([p for p in Document(tmp_path / "m.docx").paragraphs if p.text]) == 1
    s = Presentation()
    s.slides.add_slide(s.slide_layouts[5]).shapes.title.text = "Lend 40 million"
    s.save(tmp_path / "s.pptx")
    BH.set_words(tmp_path / "s.pptx", "40 million", "35 million")
    assert Presentation(tmp_path / "s.pptx").slides[0].shapes.title.text == "Lend 35 million"
    with pytest.raises(ValueError, match="No place"):
        BH.set_words(tmp_path / "s.pptx", "50 million", "1")


# ---------------------------------------------------------------------------------------------------------- the real app
@needs_window
def test_the_real_app_from_the_first_screen_to_an_answer(tmp_path, user):
    out, port = tmp_path / "out", four_ports()
    mock = subprocess.Popen([sys.executable, str(KIT / "mock_llm.py"), str(port + 9), str(tmp_path / "mock.jsonl")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        cli("start", user, "--port", port, "--out", out, "--model-url", f"http://127.0.0.1:{port + 9}/v1", timeout=300)
        assert "web browser" in cli("press", out, "Enter")    # "Sign in with meshpool" has the focus
        cli("press", out, "Tab", "Enter")                     # "Sign in" on the stand-in page
        cli("windows", out, 1)
        cli("wait", out, "--most", 20)
        cfg = (out / "home/meshpool.config").read_text()
        assert "MESHPOOL_API_KEY=" in cfg and "127.0.0.1" in cfg
        # what a new installation starts with is the app's to say: only the address and the key are ours
        first = {x for x in (KIT.parent / "app/defaults/meshpool.config").read_text().splitlines() if re.match(r"MH_\w+=.", x)}
        assert first and first <= set(cfg.splitlines())
        cli("click", out, 596, 818)                           # start using meshpool
        cli("wait", out, "--most", 5, "--settled")
        # the first screen has the mode the app ships with, not one that the tool brought along
        from meshpool_harness import config as C
        shipped = next(f[2] for f in C.FIELDS if f[0] == "MH_AGENT_PERMISSIONS")
        base = f"http://127.0.0.1:{port}"
        ask = urllib.request.Request(base + "/api/settings", headers={"X-Meshpool-Token": token(base)})
        assert json.loads(US.OPEN.open(ask, timeout=20).read())["new_chat_mode"] == shipped
        cli("attach", out, "ledger.csv", "--at", 860, 340)
        cli("click", out, 800, 357)                           # the box is lower now, under the file
        cli("type", out, "hello there")
        cli("press", out, "Enter")
        end = time.time() + 90
        while time.time() < end and not any(m["who"] == "meshpool" for m in rows(out, "messages")):
            cli("wait", out, "--most", 5)
        assert [m["who"] for m in rows(out, "messages")][:2] == ["person", "meshpool"]
        said = rows(out, "messages")[0]
        assert (said["text"], said["files"]) == ("hello there", ["ledger.csv"])       # as the person wrote it, and what went with it
        assert not rows(out, "tool")
    finally:
        subprocess.run([sys.executable, str(KIT / "user_session.py"), "stop", str(out)], capture_output=True, timeout=120)
        mock.kill()
        mock.wait()
    assert US.ours(out) == []
