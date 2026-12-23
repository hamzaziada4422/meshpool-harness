"""Everyday requests played through weak and sloppy scripted models in the real chat: does the person get what they
meant, on the first try? No model calls. Run from the repository root:

    python3 testkit/intent_bank.py            every request, each with a few of the slips (exit 1 while any fails)
    python3 testkit/intent_bank.py --every 1  every request with every slip that applies (long)
    python3 testkit/intent_bank.py promise    one slip on every request it applies to"""
import argparse
import collections
import http.server
import os
import sys
import tempfile
import threading
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "app"))


class Up(http.server.BaseHTTPRequestHandler):
    """The model's address, so the app sees it is there. No chat request gets here: Agent._post is replaced below."""
    def do_GET(self):
        b = b'{"data": [{"id": "deepseek-v4.1-flash"}]}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Up)
threading.Thread(target=up.serve_forever, daemon=True).start()
H = tempfile.mkdtemp(prefix="intent-home-")
os.environ.update(HOME=H, MESHPOOL_HOME=H + "/mp", MESHPOOL_API_KEY="test-key-1234", MESHPOOL_BASE_URL=f"http://127.0.0.1:{up.server_port}/v1",
                  MH_LEARN="0", MH_FAILURES_LOG="off", MH_INCIDENTS="off", MH_RECOVER_MIN="0", MH_GRADER="0", MH_LOOK_REVIEW="0", MH_OFFICE_FINISH_GATE="0")
from meshpool_harness.agent import core
from tests import weak_models as W

core.Agent._probe = lambda self, base, key, model: "HTTP 0: offline"
ap = argparse.ArgumentParser()
ap.add_argument("slip", nargs="?")
ap.add_argument("--every", type=int, default=12)
ap.add_argument("--part", default="0/1")
a = ap.parse_args()
k, n = map(int, a.part.split("/"))


def applies(ask, slip):
    if not ask.parts:
        return slip == "wrong_language"
    return not (slip in ("forgets_one", "stops_early") and len(ask.parts) < 2 or slip == "wrong_file" and not ask.wrong)


todo = []
for i, ask in enumerate(W.BANK):
    todo.append((ask, "clean"))
    for j, slip in enumerate(W.SLIPS):
        if applies(ask, slip) and (slip == a.slip if a.slip else slip in ("forgets_one", "wrong_file") or (i + j) % a.every == 0):
            todo.append((ask, slip))
tally = collections.defaultdict(lambda: [0, 0])
for ask, slip in todo[k::n]:
    d, m = W.folder(tempfile.mkdtemp(prefix="intent-")), W.Model()
    core.Agent._post = lambda self, base, key, body, stream, m=m: m.post(self, base, key, body, stream)
    bad, ev, s = W.run(ask, slip, d, m)
    tally[slip][0] += bool(bad)
    tally[slip][1] += 1
    print(("FAIL " if bad else "ok   ") + f"{slip:16} {ask.text[:60]!r}", "; ".join(bad), "| calls", len(m.log), flush=True)
    s.close() if hasattr(s, "close") else None
print()
for slip, (f, t) in sorted(tally.items(), key=lambda x: -x[1][0] / x[1][1]):
    print(f"{slip:16} {f} of {t} fail")
bad = sum(f for f, _ in tally.values())
print(f"{bad} of {sum(t for _, t in tally.values())} fail")
sys.stdout.flush()
os._exit(1 if bad else 0)
