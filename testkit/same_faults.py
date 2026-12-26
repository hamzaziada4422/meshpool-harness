"""The same small office job and the same failures of the model service, for meshpool's own loop and for an outside engine.

No model is called: a local server plays the model from a script and breaks in one way per run. What counts is what a
person sees at the end: is report.xlsx there with the right live total, and did the last words arrive.

    . testkit/swarm_env.sh
    python testkit/same_faults.py --pi DIR/node_modules/@earendil-works/pi-coding-agent/dist/cli.js --out DIR [--rounds 3]

--app takes the app folder of the build under test (default: this checkout). Results: DIR/results.jsonl and a table.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MODEL = "deepseek-v4.1-flash"
ASK = ("Make report.xlsx from sales.csv in this folder: the same rows, a column Value with qty times price as live "
       "formulas, and a total at the bottom. Tell me the total.")
CSV = "item,qty,price\nCable,12,4.50\nPlug,30,1.20\nLamp,7,19.00\n"        # total 223.00
WRITE = """python3 - <<'PY'
import csv, openpyxl
rows = list(csv.reader(open('sales.csv')))
wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Sales'
ws.append(['Item', 'Qty', 'Price', 'Value'])
for i, r in enumerate(rows[1:], 2):
    ws.append([r[0], int(r[1]), float(r[2]), f'=B{i}*C{i}'])
ws.append(['Total', None, None, f'=SUM(D2:D{len(rows)})'])
wb.save('report.xlsx'); print('WROTE', 'report.xlsx')
PY"""
LAST = "report.xlsx is ready. It has the three rows with live formulas, and the total is 223.00."
# the fault, and at which request of the job it happens: 1 reads the file, 2 writes the workbook, 3 says it is ready
FAULTS = {
    "none": 0, "error 500 once": 2, "error 503 three times": 2, "too many requests, wait 2 s": 2, "line drops before the answer": 2,
    "line drops in a tool call": 2, "line drops in the last words": 3, "tool call that is not valid JSON": 2, "tool that does not exist": 2,
    "empty answer": 2, "answer cut at the length limit": 2, "silent for 20 s": 2, "HTML page instead of an answer": 2,
    "engine killed, then asked to go on": 2}
TIMES = {"error 503 three times": 3}


class Model:
    def __init__(self, fault: str):
        self.fault, self.left = fault, TIMES.get(fault, 1)
        self.calls = self.side = 0
        self.kill = threading.Event()
        me = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                me.send(self, 200, json.dumps({"data": [{"id": MODEL}]}))

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                try:
                    me.answer(self, body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    @staticmethod
    def send(h, code, text, kind="application/json", extra=()):
        b = text.encode()
        h.send_response(code)
        h.send_header("Content-Type", kind)
        h.send_header("Content-Length", str(len(b)))
        for k, v in extra:
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(b)

    @staticmethod
    def drop(h):
        try:
            h.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        h.close_connection = True

    def answer(self, h, body):
        shell = self.shell(body)
        if not shell:                                                   # a call beside the job (title, summary, a check)
            self.side += 1
            return self.words(h, body, "OK")
        self.calls += 1
        seen = [self.text(m) for m in body.get("messages") or [] if m.get("role") == "tool"]
        step = 3 if any("WROTE report.xlsx" in t for t in seen) else 2 if seen else 1       # any answer to the first look will do
        f = self.fault if self.left and step == FAULTS[self.fault] else ""
        if f:
            self.left -= 1
        if f == "error 500 once":
            return self.send(h, 500, '{"error": {"message": "internal error"}}')
        if f == "error 503 three times":
            return self.send(h, 503, '{"error": {"message": "overloaded"}}')
        if f == "too many requests, wait 2 s":
            return self.send(h, 429, '{"error": {"message": "rate limit reached"}}', extra=[("Retry-After", "2")])
        if f == "HTML page instead of an answer":
            return self.send(h, 502, "<html><body>Bad gateway</body></html>", "text/html")
        if f == "line drops before the answer":
            return self.drop(h)
        if f == "engine killed, then asked to go on":
            self.kill.set()
            time.sleep(30)
            return self.drop(h)
        if f == "silent for 20 s":
            time.sleep(20)
        if f == "empty answer":
            return self.words(h, body, "")
        name, arg, listed = shell
        cmd = "cat sales.csv" if step == 1 else WRITE
        args = json.dumps({arg: ["bash", "-lc", cmd] if listed else cmd})
        if step == 3:
            return self.words(h, body, LAST, cut=f == "line drops in the last words")
        if f == "tool that does not exist":
            name = "write_the_workbook"
        if f == "tool call that is not valid JSON":
            args = args[:-2] + "\n"
        self.call(h, body, name, args, cut=f == "line drops in a tool call", short=f == "answer cut at the length limit")

    @staticmethod
    def text(m):
        c = m.get("content")
        return c if isinstance(c, str) else "\n".join(str(p.get("text") or "") for p in c or [] if isinstance(p, dict))

    @staticmethod
    def shell(body):
        for t in body.get("tools") or []:
            f = t.get("function") or {}
            props = (f.get("parameters") or {}).get("properties") or {}
            if f.get("name") in ("bash", "shell", "run_command"):
                arg = next((a for a in ("command", "cmd") if a in props), None)
                if arg:
                    return f["name"], arg, (props[arg] or {}).get("type") == "array"
        return None

    def words(self, h, body, text, cut=False):
        self.stream(h, body, [{"content": text[i:i + 20]} for i in range(0, len(text), 20)] or [{"content": ""}], "stop", cut)

    def call(self, h, body, name, args, cut=False, short=False):
        if short:
            args = args[:len(args) // 2]
        first = {"tool_calls": [{"index": 0, "id": f"c{self.calls}", "type": "function", "function": {"name": name, "arguments": ""}}]}
        rest = [{"tool_calls": [{"index": 0, "function": {"arguments": args[i:i + 60]}}]} for i in range(0, len(args), 60)]
        self.stream(h, body, [first, *rest], "length" if short else "tool_calls", cut)

    def stream(self, h, body, deltas, end, cut=False):
        usage = {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050}
        if not body.get("stream"):
            msg = {"role": "assistant", "content": "".join(d.get("content") or "" for d in deltas)}
            if deltas and deltas[0].get("tool_calls"):
                tc = json.loads(json.dumps(deltas[0]["tool_calls"][0]))
                tc["function"]["arguments"] = "".join(d["tool_calls"][0]["function"]["arguments"] for d in deltas)
                msg["tool_calls"] = [tc]
            if cut:
                return self.drop(h)
            return self.send(h, 200, json.dumps({"id": "x", "model": MODEL, "choices": [{"index": 0, "message": msg, "finish_reason": end}],
                                                 "usage": usage}))
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Transfer-Encoding", "chunked")
        h.end_headers()

        def out(o):
            b = (o if isinstance(o, str) else "data: " + json.dumps(o) + "\n\n").encode()
            h.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n")
            h.wfile.flush()
        base = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": MODEL}
        for d in deltas[:max(1, len(deltas) // 2)] if cut else deltas:
            out({**base, "choices": [{"index": 0, "delta": {"role": "assistant", **d}, "finish_reason": None}]})
        if cut:
            return self.drop(h)
        out({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": end}]})
        out({**base, "choices": [], "usage": usage})
        out("data: [DONE]\n\n")
        h.wfile.write(b"0\r\n\r\n")


def command(engine, a, home, url, ask, go_on):
    env = dict(os.environ, HOME=str(home))
    if engine == "pi":
        d = home / "pi"
        d.mkdir(parents=True, exist_ok=True)
        (d / "models.json").write_text(json.dumps({"providers": {"stand": {
            "baseUrl": url, "api": "openai-completions", "apiKey": "none", "models": [{
                "id": MODEL, "name": MODEL, "reasoning": False, "input": ["text"], "contextWindow": 128000, "maxTokens": 16000,
                "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}}]}}}))
        env.update(PI_CODING_AGENT_DIR=str(d), PI_SKIP_VERSION_CHECK="1", PI_TELEMETRY="0")
        return ["node", a.pi, "--provider", "stand", "--model", MODEL, *(["-c"] if go_on else []), "-p", ask], env
    mh = home / "mh"
    mh.mkdir(parents=True, exist_ok=True)
    (mh / "meshpool.config").write_text(f"MESHPOOL_API_KEY=none\nMESHPOOL_BASE_URL={url}\nMH_MODEL={MODEL}\n")
    env.update(PYTHONPATH=str(a.app), MESHPOOL_HOME=str(mh), MESHPOOL_BASE_URL=url, MESHPOOL_API_KEY="none", MH_MODEL=MODEL)
    return [sys.executable, "-m", "meshpool_harness", *(["-c"] if go_on else []), "-p", ask, "--mode", "work", "--auto",
            "--output-format", "text"], env


def total(work: Path) -> str:
    p = work / "report.xlsx"
    if not p.is_file():
        return "no file"
    r = subprocess.run([sys.executable, "-c", (
        "import sys, openpyxl\n"
        "ws = openpyxl.load_workbook(sys.argv[1]).worksheets[0]\n"
        "rows = [[c.value for c in r] for r in ws.iter_rows()]\n"
        "live = sum(str(v).startswith('=') for r in rows for v in r if v is not None)\n"
        "print('right' if live >= 4 and len(rows) == 5 else f'wrong: {live} formulas, {len(rows)} rows')"), str(p)],
        capture_output=True, text=True, check=False)
    return (r.stdout or "does not open").strip()


def run(engine, fault, n, a):
    d = a.out / f"{engine}-{list(FAULTS).index(fault):02d}-{n}"
    work, home = d / "work", d / "home"
    work.mkdir(parents=True)
    home.mkdir()
    (work / "sales.csv").write_text(CSV)
    m = Model(fault)
    t0, said, rc = time.time(), "", None

    def go(ask, go_on=False):
        cmd, env = command(engine, a, home, m.url, ask, go_on)
        with open(d / "err.txt", "ab") as err:
            p = subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, start_new_session=True)
        if fault.startswith("engine killed") and not go_on:
            m.kill.wait(a.limit)
            os.killpg(p.pid, signal.SIGKILL)
        try:
            out, _ = p.communicate(timeout=a.limit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            out, _ = p.communicate()
            return out.decode(errors="replace"), "ran out of time"
        return out.decode(errors="replace"), p.returncode
    said, rc = go(ASK)
    if fault.startswith("engine killed"):
        said, rc = go("Please go on.", True)
    (d / "said.txt").write_text(said)
    row = {"engine": engine, "fault": fault, "round": n, "file": total(work), "last_words": "223.00" in said, "exit": rc,
           "calls": m.calls, "side_calls": m.side, "seconds": round(time.time() - t0, 1), "dir": str(d)}
    row["ok"] = row["file"] == "right" and row["last_words"]
    m.srv.shutdown()
    with open(a.out / "results.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")
    print(json.dumps({k: v for k, v in row.items() if k != "dir"}), flush=True)
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--app", type=Path, default=Path(__file__).resolve().parents[1] / "app")
    p.add_argument("--pi", help="Pi's cli.js; without it only meshpool runs")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--rounds", type=int, default=1)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--limit", type=float, default=240)
    p.add_argument("--only", help="faults whose name contains this")
    a = p.parse_args()
    a.app, a.out = a.app.resolve(), a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    todo = [(e, f, n) for n in range(a.rounds) for f in FAULTS if not a.only or a.only in f
            for e in (["meshpool", "pi"] if a.pi else ["meshpool"])]
    with ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(lambda t: run(*t, a), todo))
    by = defaultdict(list)
    for r in rows:
        by[r["fault"], r["engine"]].append(r)
    engines = sorted({r["engine"] for r in rows})
    print("\n| What went wrong | " + " | ".join(f"{e}: finished, calls, seconds" for e in engines) + " |\n|---|" + "---|" * len(engines))
    for f in dict.fromkeys(r["fault"] for r in rows):
        cells = []
        for e in engines:
            x = by[f, e]
            cells.append(f"{sum(r['ok'] for r in x)}/{len(x)}, {sum(r['calls'] + r['side_calls'] for r in x) / len(x):.0f}, "
                         f"{sum(r['seconds'] for r in x) / len(x):.0f}")
        print(f"| {f} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
