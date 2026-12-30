"""Stop must stop, for every harness, whatever the agent is waiting on. Against a running app and the mock model.

  python stop_check.py PROJECT_DIR [BASE_URL]

Cases: a model that takes 30 s to answer; a tool call that blocks for 30 s (built-in agents); a 25 s command. Each
is stopped after 2 s of work. Pass: the thread is idle within 5 s of Stop, nothing from the stopped request appears
afterwards, and the next message is answered normally.

Stop now (the built-in agents), on the same waits and on a file that never answers (a named pipe): the thread is ready
within 5 s, no program that runs in PROJECT_DIR is left, the message sent at once is answered, once, and nothing of the
turn that was left shows up when the file answers after all. The app needs MH_ALLOW_PRIVATE_FETCH=1
(and NO_PROXY=127.0.0.1 where a proxy is set), or the slow page is refused at once.
"""
import http.server
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.request

import psutil
from ui_token import token as _ui_token  # noqa: E402  (the launch key, testkit/ui_token.py)

P = sys.argv[1]
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8799"
TOK = _ui_token(BASE)
RESULTS = []


def call(path, body=None, timeout=60):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-Meshpool-Token": TOK, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {str(detail)[:300]}"), flush=True)


class Slow(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(30)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<html><body>slow page</body></html>")

    def log_message(self, *a):
        pass


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", port), Slow).serve_forever, daemon=True).start()
SLOW_URL = f"http://127.0.0.1:{port}/page"


def state(sid):
    return call(f"/api/agent/{sid}?since=1000000").get("state")


def events(sid):
    return call(f"/api/agent/{sid}?since=0").get("events", [])


def stop_case(hid, kind, text, label):
    v = call("/api/agent", {"workdir": P, "harness": hid, "kind": kind, "mode": "auto"})
    sid = v["id"]
    time.sleep(1.5)
    call(f"/api/agent/{sid}/send", {"text": text})
    t0 = time.time()
    while state(sid) != "working" and time.time() - t0 < 30:
        time.sleep(0.2)
    time.sleep(2)
    n_before = len(events(sid))
    call(f"/api/agent/{sid}/stop", {})
    t1 = time.time()
    while state(sid) not in ("idle", "saved") and time.time() - t1 < 15:
        time.sleep(0.1)
    took = time.time() - t1
    check(f"[{hid}] {label}: stops within 5 s", took <= 5, f"{took:.1f} s, state {state(sid)}")
    time.sleep(1)
    evs = events(sid)
    said = [e for e in evs if e["type"] == "interrupted" or "Stopped" in (e.get("text") or "")]
    check(f"[{hid}] {label}: says it stopped", said, [e["type"] for e in evs[-6:]])
    return sid, n_before


def leak_and_continue(hid, sid, marker):
    time.sleep(32)                                     # past the point the stopped request would have answered
    evs = events(sid)
    leaked = [e for e in evs if marker in (e.get("text") or "") or marker in str(e.get("output") or "")]
    check(f"[{hid}] nothing from the stopped request appears later", not leaked, leaked[:1])
    call(f"/api/agent/{sid}/send", {"text": "say hello"})
    t0 = time.time()
    while time.time() - t0 < 60:
        evs = events(sid)
        if state(sid) == "idle" and evs and evs[-1]["type"] == "turn_end":
            break
        time.sleep(0.5)
    last = [e.get("text") or "" for e in evs if e["type"] == "assistant"]
    check(f"[{hid}] the next message is answered", last and "done thinking" not in last[-1].lower(), last[-1:])


def programs(but=()):
    """What runs in PROJECT_DIR: a command and its children, by process id."""
    out, here = {}, os.path.realpath(P)
    for p in psutil.process_iter():
        try:
            if p.pid not in (os.getpid(), *but) and p.cwd() == here and p.status() != "zombie":
                out[p.pid] = " ".join(p.cmdline())[-80:]
        except psutil.Error:
            continue
    return out


def now_case(hid, kind, text, label, late=None):
    sid = call("/api/agent", {"workdir": P, "harness": hid, "kind": kind, "mode": "auto"})["id"]
    time.sleep(1.5)
    earlier = programs()
    call(f"/api/agent/{sid}/send", {"text": text})
    t0 = time.time()
    while state(sid) != "working" and time.time() - t0 < 30:
        time.sleep(0.2)
    time.sleep(2)
    check(f"[{hid}] Stop now, {label}: it is at work before", state(sid) == "working", events(sid)[-3:])
    call(f"/api/agent/{sid}/stop", {})
    call(f"/api/agent/{sid}/stop", {"now": True})
    t1 = time.time()
    while state(sid) != "idle" and time.time() - t1 < 20:
        time.sleep(0.1)
    took = time.time() - t1
    check(f"[{hid}] Stop now, {label}: ready within 5 s ({took:.1f} s)", took <= 5, state(sid))
    left = programs(earlier)
    check(f"[{hid}] Stop now, {label}: no program left", not left, left)
    n = len(events(sid))
    call(f"/api/agent/{sid}/send", {"text": "markdown demo"})
    if late:
        late()
    t0 = time.time()
    while time.time() - t0 < 60 and not (state(sid) == "idle" and any(e["type"] == "turn_end" for e in events(sid)[n:])):
        time.sleep(0.3)
    time.sleep(2)
    new = events(sid)[n:]
    got = [sum(e["type"] == t for e in new) for t in ("user", "assistant", "turn_end")]
    check(f"[{hid}] Stop now, {label}: the next message runs once", got == [1, 1, 1], [e["type"] for e in new])
    check(f"[{hid}] Stop now, {label}: nothing of the old turn follows", not [e for e in new if e["type"].startswith("tool")
          or e["type"] == "interrupted"], new)


LISTED = {h["id"] for h in call("/api/harnesses").get("harnesses", [])}
for hid, kind in (("meshpool-code", "code"), ("meshpool-work", "cowork"), ("hermes", "cowork")):
    if hid == "hermes" and hid not in LISTED:
        print("note: Hermes comes with the packaged app; not in this build", flush=True)
        continue
    sid, _ = stop_case(hid, kind, "think slowly please", "slow model")
    leak_and_continue(hid, sid, "done thinking")
    stop_case(hid, kind, "long task please", "long command")
for hid, kind in (("meshpool-code", "code"), ("meshpool-work", "cowork")):
    stop_case(hid, kind, f"fetch the slow page {SLOW_URL}", "slow tool")
for hid, kind in (("meshpool-code", "code"), ("meshpool-work", "cowork")):
    now_case(hid, kind, "think slowly please", "slow model")
    now_case(hid, kind, "long task please", "long command")
    now_case(hid, kind, f"fetch the slow page {SLOW_URL}-{hid}", "slow tool")      # (one read before is remembered)
if hasattr(os, "mkfifo"):
    pipe = os.path.join(P, "report.pdf")
    os.mkfifo(pipe)

    def answers():
        try:                                            # something waits to read: it gets an end of file
            os.close(os.open(pipe, os.O_WRONLY | os.O_NONBLOCK))
        except OSError:
            pass
    now_case("meshpool-work", "cowork", "read the pdf", "a file that never answers", answers)
    os.unlink(pipe)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
