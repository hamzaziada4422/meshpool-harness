"""What every area of testkit/technical.py stands on: one real app on a throwaway data folder, and a model that is a
script. Nothing is paid and nothing leaves this computer.

The model answers a message that holds a tag, "(ref qabz)", with the steps written for that tag, one step a call:
  {"calls": [["write_file", {...}], ...]}   tool calls, by their short name in whatever tool set the chat has
  {"text": "...", "wps": 40}                words, 40 a second (no "wps": at once)
  {"fault": "drop" | "half" | "empty" | "nonsense" | "html" | "slow:8" | "429" | "500" | "hang"}
Any step may have "wait": "name": it is held until go("name"); with "hold": "name" it is held after its last word. A script in a browser reaches the same two over HTTP
(POST /lab/case, POST /lab/go), so that it can make something happen at the moment it is looking.
A call that is not the chat itself (a title, a review, a summary) gets a short plain answer."""
from __future__ import annotations

import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
KEY = "sk-lab-SECRET-9f8e7d6c5b4a39281706"           # a made-up key: the safety area looks for it in logs and exports
MODEL = "deepseek-v4.1-flash"
OFFICE_TOOLS = {"edit_office_file", "make_document", "make_pdf", "read_document", "convert_document", "deck_structure", "excel_whatif", "excel_restyle",
                "excel_style", "excel_map", "recalc_and_read", "check_workbook", "check_document", "check_deck", "make_deck", "house_template",
                "add_chart", "add_table", "write_cells"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_n, _nl = [700], threading.Lock()


def new_tag() -> str:
    """Letters only: a number in a message would be a figure to the app's checks."""
    with _nl:
        _n[0] += 1
        n, s = _n[0], ""
    while n >= 0:
        n, s = n // 26 - 1, "abcdefghijklmnopqrstuvwxyz"[n % 26] + s
    return f"(ref q{s}z)"


def _text(m) -> str:
    c = m.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))


class Script:
    """The model."""

    def __init__(self, port: int = 0):
        self.cases: dict[str, dict] = {}
        self.gates: dict[str, threading.Event] = {}
        self.seen: list[dict] = []                   # one row a call: what was asked, for which tag, which step went out
        self.tools: dict[str, list] = {}             # the tool sets that were offered
        self.keep_bodies, self.last_len = False, 3000
        self.down = ""                               # a fault for every call: the gateway itself is ill
        self.lock = threading.Lock()
        lab = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, code, d, kind="application/json"):
                b = d if isinstance(d, bytes) else json.dumps(d).encode()
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/lab/seen":
                    return self.reply(200, [{k: v for k, v in s.items() if k != "body"} for s in lab.seen])
                self.reply(404 if self.path.endswith("/info") else 200, {"object": "list", "data": [
                    {"id": MODEL, "object": "model", "context_length": 1_000_000}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path == "/lab/case":
                    lab.case(body["tag"], body["steps"])
                    return self.reply(200, {})
                if self.path == "/lab/go":
                    lab.go(body["name"])
                    return self.reply(200, {})
                if "messages" not in body:
                    return self.reply(404, {"error": {"message": "not here"}})
                try:
                    lab.answer(self, body)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True

        class Srv(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 128
        self.srv = Srv(("127.0.0.1", port), H)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def case(self, tag, steps):
        self.cases[tag] = {"steps": steps, "k": 0, "faulty": any("fault" in s for s in steps)}

    def gate(self, name) -> threading.Event:
        with self.lock:
            return self.gates.setdefault(name, threading.Event())

    def go(self, name):
        self.gate(name).set()

    @staticmethod
    def call(name, args, names):
        """The tool as this chat calls it. A chat with no write_file or edit gets a command that does the same."""
        full = next((n for n in names if n == name or n.endswith("__" + name)), None)
        if not full and name in ("write_file", "edit"):
            src = f"p={args['path']!r}; " + (
                f"s=open(p,encoding='utf-8').read(); assert {args['old']!r} in s; open(p,'w',encoding='utf-8').write(s.replace({args['old']!r},{args['new']!r}))"
                if name == "edit" else f"open(p,'w',encoding='utf-8').write({args['content']!r})")
            name, args = "shell", {"command": "python3 -c " + shlex.quote(src)}
        if name == "shell":
            full = next((n for n in ("exec_command", "shell", "bash", "terminal") if n in names), "shell")
            args = {"cmd": args["command"]} if full == "exec_command" else args
        if not full and name in OFFICE_TOOLS:              # the chat finds these by name; the app takes a call to one it has not listed
            full = "mcp__meshpool-office__" + name
        return full or name, args

    def answer(self, h, body):
        msgs, names = body.get("messages") or [], [t["function"]["name"] for t in body.get("tools") or []]
        case, at, tag = None, -1, ""
        for i, m in enumerate(msgs):
            if m["role"] == "user":
                for t in re.findall(r"\(ref q[a-z]+z\)", _text(m)):
                    if t in self.cases and t != tag:      # a check at the end of a turn quotes the message: the first one counts
                        case, at, tag = self.cases[t], i, t
        main = case is not None and len(names) > 3
        row = {"t": time.time(), "tag": tag, "main": main, "tools": len(names), "last": _text(msgs[-1])[-self.last_len:] if msgs else "",
               "system": _text(msgs[0])[:120] if msgs else "", "size": len(json.dumps(msgs)), "step": None}
        if self.keep_bodies:
            row["body"] = body
        self.seen.append(row)
        step = {"text": "Update"}
        if main:
            self.tools.setdefault(" ".join(sorted(names)), names)
            with self.lock:
                # with a fault among the steps they go out one a call; without, the step follows from what the chat holds,
                # so that a chat that was cut off and goes on is not a step ahead of itself
                k = case["k"] if case["faulty"] else sum(m["role"] == "assistant" for m in msgs[at + 1:])
                case["k"] += 1
            step = case["steps"][k] if k < len(case["steps"]) else {"text": "Done."}
            row["step"] = k
        if self.down:
            step = {"fault": self.down}
        if step.get("wait"):
            self.gate(step["wait"]).wait(300)
        if step.get("delay"):
            time.sleep(step["delay"])
        self.send(h, body, step, names)

    def send(self, h, body, step, names):
        fault, text = step.get("fault", ""), step.get("text") or ""
        if fault == "drop":
            h.close_connection = True
            return h.connection.shutdown(socket.SHUT_RDWR)
        if fault == "hang":
            time.sleep(3600)
        if fault.startswith("slow"):
            time.sleep(float(fault.split(":")[1]))
            text = text or "Done."
        if fault in ("429", "500", "503"):
            return h.reply(int(fault), {"error": {"message": "the model service is busy", "code": int(fault)}})
        if fault == "html":
            return h.reply(200, b"<html><body><h1>Sign in to the hotel network</h1></body></html>", "text/html")
        if fault == "nonsense":
            text = "\ufffd{]]>;; NaN <|im_end|> 0x" + "qwz " * 40
        if fault == "half":
            text = text or "I looked at the file and the first thing I will change in it is the"
        calls = [self.call(n, a, names) for n, a in step.get("calls") or []]
        tc = [{"id": f"call_{time.time_ns()}_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a, ensure_ascii=False)}}
              for i, (n, a) in enumerate(calls)]
        usage = {"prompt_tokens": max(500, len(json.dumps(body)) // 4), "completion_tokens": 40, "total_tokens": 1000}
        end = "tool_calls" if tc else "stop"
        base = {"id": "x", "model": body.get("model")}
        if not body.get("stream"):
            msg = {"role": "assistant", "content": text or None, **({"tool_calls": tc} if tc else {})}
            return h.reply(200, {**base, "choices": [{"index": 0, "message": msg, "finish_reason": end}], "usage": usage})
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Connection", "close")
        h.end_headers()
        h.close_connection = True

        def ev(delta, **more):
            u = more.pop("usage", None)
            d = {**base, "choices": [{"index": 0, "delta": delta, **more}], **({"usage": u} if u else {})}
            h.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
            h.wfile.flush()
        parts = [p for p in re.findall(r"\S*\s*", text) if p]
        for i, w in enumerate(parts):
            ev({"content": w})
            if step.get("wps"):
                time.sleep(1 / step["wps"])
            if fault == "half" and i >= len(parts) // 2:
                return
        if step.get("hold"):                              # all is written, and the answer isn't over
            self.gate(step["hold"]).wait(300)
        for i, c in enumerate(tc):
            a = c["function"]["arguments"]
            ev({"tool_calls": [{"index": i, **c, "function": {"name": c["function"]["name"], "arguments": ""}}]})
            for k in range(0, len(a), 4000):
                ev({"tool_calls": [{"index": i, "function": {"arguments": a[k:k + 4000]}}]})
        ev({}, finish_reason=end, usage=usage)
        h.wfile.write(b"data: [DONE]\n\n")
        h.wfile.flush()

    def close(self):
        for g in list(self.gates.values()):
            g.set()
        self.srv.shutdown()


def clean_env(home: Path, extra: dict | None = None) -> dict:
    """No keys, no accounts, no way out, whoever runs this."""
    mine = re.compile(r"^(CLAUDE|ANTHROPIC|OPENAI|CODEX|AWS|GH|GITHUB|GOOGLE|AZURE|GEMINI|DEEPSEEK|MESHPOOL|MH|NODE)_|^CLAUDECODE$|^PYTHON(PATH|HOME)$")
    env = {k: v for k, v in os.environ.items() if not mine.match(k)}
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env[k] = env[k.lower()] = "http://127.0.0.1:9"
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost,::1"
    env.update(MESHPOOL_HOME=str(home), HOME=str(home / "user"), MESHPOOL_PRINT_LAUNCH_URL="1", MH_UI_OPEN_PAGE="1", MH_BROWSER_HEADLESS="1",
               MH_ALLOW_SYSTEM_SOFFICE="1", MH_FETCH_LOGOS="0", MH_LEARN="0", TMPDIR=str(home / "tmp"), PYTHONUNBUFFERED="1")
    env.update(extra or {})
    return env


class App:
    """The app of APP_DIR, on WORK/home. start() and kill() can be called again and again on the same data."""

    def __init__(self, app_dir: Path, work: Path, model: Script | None = None, env: dict | None = None, start: bool = True):
        self.dir, self.work, self.home, self.extra = Path(app_dir).resolve(), Path(work), Path(work) / "home", env or {}
        self.model, self.own_model = model or Script(), model is None
        for d in ("user", "tmp"):
            (self.home / d).mkdir(parents=True, exist_ok=True)
        (self.home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{self.model.port}/v1\nMESHPOOL_API_KEY={KEY}\n")
        self.port, self.proc, self.n, self.under = free_port(), None, 0, []
        if start:
            self.start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}"

    def start(self, limit: float = 180) -> float:
        self.n += 1
        self.log = self.work / f"app-{self.n}.log"
        t0 = time.time()
        self.proc = subprocess.Popen([*self.under, sys.executable, "-m", "meshpool_harness", "ui", "--port", str(self.port), "--no-browser"], cwd=str(self.dir),
                                     env=clean_env(self.home, self.extra), stdout=open(self.log, "w"), stderr=subprocess.STDOUT, start_new_session=True)
        while True:
            got = re.search(r"http://127\.0\.0\.1:(\d+)/", self.log.read_text(errors="replace"))
            if got:                                  # the app takes the next free port when this one is still closing
                self.port = int(got[1])
                try:
                    urllib.request.urlopen(self.base + "/", timeout=5).read()
                    break
                except OSError:
                    pass
            if self.proc.poll() is not None or time.time() - t0 > limit:
                raise RuntimeError("the app did not start: " + self.log.read_text(errors="replace")[-1500:])
            time.sleep(0.1)
        from ui_token import token
        self.token = token(self.base, log=self.log)
        return time.time() - t0

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def kill(self):
        """As a power cut does it: the app and everything it started, at once."""
        self._end(signal.SIGKILL)

    def stop(self):
        self._end(signal.SIGTERM)

    def _end(self, sig):
        if not self.proc:
            return
        for s in (sig, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, s)
                self.proc.wait(20)
                break
            except ProcessLookupError:
                break
            except subprocess.TimeoutExpired:
                continue
        self.left = self.programs()
        for p in self.left:
            try:
                os.kill(p, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.proc = None

    def programs(self) -> list[int]:
        """What runs on this data folder, the app included."""
        out, mine = [], f"MESHPOOL_HOME={self.home}\0".encode()
        for p in Path("/proc").iterdir():
            if p.name.isdigit() and int(p.name) != os.getpid():
                try:
                    if mine in (p / "environ").read_bytes() + b"\0":
                        out.append(int(p.name))
                except OSError:
                    pass
        return out

    def close(self):
        self.stop()
        if self.own_model:
            self.model.close()

    def raw(self, path, body=None, timeout=120, method=None) -> tuple[int, bytes]:
        r = urllib.request.Request(self.base + path, data=None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode(),
                                   method=method, headers={"X-Meshpool-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=timeout) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def api(self, path, body=None, timeout=120):
        code, b = self.raw(path, body, timeout)
        try:
            v = json.loads(b or b"{}")
        except ValueError:
            v = {"error": b[:300].decode("utf-8", "replace")}
        if code >= 400 and isinstance(v, dict):
            v.setdefault("error", f"HTTP {code}")
        return v

    def project(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        self.api("/api/projects", {"action": "add", "path": str(path)})
        return path

    def chat(self, workdir: Path, kind="cowork", mode="bypass", harness=None) -> str:
        r = self.api("/api/agent", {"workdir": str(workdir), "harness": harness or ("meshpool-code" if kind == "code" else "meshpool-work"), "kind": kind, "mode": mode})
        if "id" not in r:
            raise RuntimeError(f"no chat: {r}")
        return r["id"]

    def send(self, sid: str, text: str, steps: list | None = None, tag: str = ""):
        if steps is not None:
            tag = tag or new_tag()
            self.model.case(tag, steps)
        return self.api(f"/api/agent/{sid}/send", {"text": f"{text} {tag}".strip(), "images": [], "files": []})

    def view(self, sid: str, since: int = 0) -> dict:
        return self.api(f"/api/agent/{sid}?since={since}")

    def wait(self, sid: str, limit: float = 180, since: int = 0) -> dict:
        """Until the chat is quiet, or stands at a question. v["stuck"] when neither came in time."""
        t0 = time.time()
        time.sleep(0.4)
        while True:
            v = self.view(sid, since)
            if v.get("state") in ("idle", "error", "approval", "waiting", "question"):
                return v
            if time.time() - t0 > limit:
                v["stuck"] = True
                return v
            time.sleep(0.15)
