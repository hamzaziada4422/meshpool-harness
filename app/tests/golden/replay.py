"""A replay model: a real HTTP endpoint (OpenAI chat/completions, streaming) that behaves the way real models do.

The golden flows drive the real agent loop, real transport and real tools against this. What it can do beyond saying
text or calling a tool, each taken from an incident that reached a person:
  Say(text)                       a plain reply
  Call(name, args)                a tool call (args: dict, or a function of the request for a name the request offers)
  Truncated(name, args_prefix)    a tool call cut at the output limit: finish_reason "length", the arguments' JSON unfinished
                                  (Edita: the one-shot write hit the 8192-token cap)
  Stall(text)                     promises work ("Writing the model now") and ends the turn with no tool call
  HttpError(code, body)           the provider answers an error status (429, 500, 502, 529)
  Drop(after_bytes)               the connection dies mid-stream (the laptop lost its network)
  Hang(seconds)                   no bytes for a while (a stalled stream)
Steps are consumed in order; the last repeats unless `then` says otherwise. Every request is kept in .requests for asserts.
"""
from __future__ import annotations

import http.server
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Say:
    text: str


@dataclass
class Call:
    name: str
    args: Any                                   # dict, or fn(request_body) -> dict
    text: str = ""                              # words before the call, as models do


@dataclass
class Do:
    """A step decided when the request arrives: fn(request_body) -> another step. How a scripted model picks the tool
    names this chat offers (a Code chat has apply_patch and shell, a classic one write_file and bash) instead of
    assuming them."""
    fn: Callable


@dataclass
class Truncated:
    name: str
    args_prefix: str                            # the part of the arguments JSON that arrived


@dataclass
class Stall:
    text: str = "I'll write the model now."


@dataclass
class HttpError:
    code: int = 500
    body: str = '{"error":{"message":"upstream error","type":"server_error"}}'


@dataclass
class Drop:
    after_bytes: int = 120


@dataclass
class Hang:
    seconds: float = 3.0


@dataclass
class Replay:
    steps: list = field(default_factory=list)
    requests: list = field(default_factory=list)
    probes: list = field(default_factory=list)
    hits: list = field(default_factory=list)
    repeat_last: bool = True
    outage: int = 0                  # the first N requests of any kind (health checks too) get 503: the network is down, then back

    def __post_init__(self):
        self._n = 0
        self._lock = threading.Lock()
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = {}
                outer.hits.append(("POST", self.path, sorted(body)[:6]))
                with outer._lock:
                    down = outer.outage > 0
                    outer.outage -= 1 if down else 0
                if down:
                    self._json(503, {"error": {"message": "service unavailable", "type": "unavailable"}})
                    return
                if "messages" in body and body.get("max_tokens") == 1 and len(body["messages"]) == 1 and "tools" not in body:
                    outer.probes.append(body)               # the app's one-token health check: answered, not a turn
                    self._json(200, {"id": "p", "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                                                              "finish_reason": "length"}],
                                     "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}})
                    return
                if "messages" not in body:                 # a model probe or a health check: not a turn of the script
                    outer.probes.append(body)
                    self._json(200, {"id": "p", "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                                                              "finish_reason": "stop"}], "usage": {}})
                    return
                with outer._lock:
                    outer.requests.append(body)
                    k = outer._n
                    outer._n += 1
                if k >= len(outer.steps) and not outer.repeat_last:
                    self._json(500, {"error": {"message": "replay script exhausted"}})
                    return
                step = outer.steps[min(k, len(outer.steps) - 1)]
                outer._serve(self, step, body)

            def do_GET(self):
                outer.hits.append(("GET", self.path))
                self._json(200, {"data": [{"id": "replay-model"}]})

            def _json(self, code, obj):
                out = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    # ------------------------------------------------------------ one answer
    def _serve(self, h, step, body):
        if isinstance(step, HttpError):
            out = step.body.encode()
            h.send_response(step.code)
            h.send_header("Content-Type", "application/json")
            h.send_header("Content-Length", str(len(out)))
            h.end_headers()
            h.wfile.write(out)
            return
        while isinstance(step, Do):
            step = step.fn(body)
        if isinstance(step, HttpError):
            return self._serve(h, step, body)
        if isinstance(step, Hang):
            time.sleep(step.seconds)
            step = Say("(late)")
        stream = bool(body.get("stream"))
        events = self._events(step, body)
        if not stream:
            h._json(200, self._whole(step, body))
            return
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Connection", "close")
        h.end_headers()
        sent = 0
        for ev in events:
            blob = b"data: " + json.dumps(ev).encode() + b"\n\n"
            if isinstance(step, Drop) and sent + len(blob) > step.after_bytes:
                h.wfile.write(blob[: max(0, step.after_bytes - sent)])
                h.wfile.flush()
                h.close_connection = True
                try:
                    h.connection.shutdown(2)
                except OSError:
                    pass
                return
            h.wfile.write(blob)
            sent += len(blob)
        h.wfile.write(b"data: [DONE]\n\n")
        h.wfile.flush()
        h.close_connection = True

    @staticmethod
    def _usage(body):
        return {"prompt_tokens": 1200, "completion_tokens": 60, "total_tokens": 1260}

    def _resolve(self, step, body):
        while isinstance(step, Do):
            step = step.fn(body)
        if isinstance(step, Drop):
            step = Say("This reply was cut off by the network before it finished. " * 3)
        if isinstance(step, Stall):
            return {"content": step.text, "tool_calls": None, "finish": "stop"}
        if isinstance(step, Say):
            return {"content": step.text, "tool_calls": None, "finish": "stop"}
        if isinstance(step, Truncated):
            return {"content": "", "tool_calls": [("call_t", step.name, step.args_prefix)], "finish": "length"}
        if isinstance(step, Call):
            args = step.args(body) if callable(step.args) else step.args
            return {"content": step.text, "tool_calls": [("call_" + str(self._n), step.name, json.dumps(args))],
                    "finish": "tool_calls"}
        raise TypeError(step)

    def _events(self, step, body):
        r = self._resolve(step, body)
        base = {"id": "chatcmpl-replay", "object": "chat.completion.chunk", "model": body.get("model", "replay-model")}
        evs = [{**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}]
        text = r["content"] or ""
        for i in range(0, len(text), 40):
            evs.append({**base, "choices": [{"index": 0, "delta": {"content": text[i:i + 40]}, "finish_reason": None}]})
        for k, (cid, name, args) in enumerate(r["tool_calls"] or []):
            evs.append({**base, "choices": [{"index": 0, "delta": {"tool_calls": [{"index": k, "id": cid, "type": "function",
                                                                                   "function": {"name": name, "arguments": ""}}]},
                                             "finish_reason": None}]})
            for i in range(0, len(args), 400):
                evs.append({**base, "choices": [{"index": 0, "delta": {"tool_calls": [{"index": k, "function": {
                    "arguments": args[i:i + 400]}}]}, "finish_reason": None}]})
        evs.append({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": r["finish"]}], "usage": self._usage(body)})
        return evs

    def _whole(self, step, body):
        r = self._resolve(step, body)
        msg = {"role": "assistant", "content": r["content"] or None}
        if r["tool_calls"]:
            msg["tool_calls"] = [{"id": c, "type": "function", "function": {"name": n, "arguments": a}}
                                 for c, n, a in r["tool_calls"]]
        return {"id": "chatcmpl-replay", "object": "chat.completion", "model": body.get("model", "replay-model"),
                "choices": [{"index": 0, "message": msg, "finish_reason": r["finish"]}], "usage": self._usage(body)}

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    # ------------------------------------------------------------ helpers for asserts
    def tool_names(self, k=0):
        return [(t.get("function") or {}).get("name") for t in (self.requests[k].get("tools") or [])]


# ---------------------------------------------------------------- tool-set helpers
def offered(body) -> set:
    return {(t.get("function") or {}).get("name") for t in (body.get("tools") or [])}


def write_file(path: str, content: str, truncate_at: int | None = None):
    """Write `path` with the file tool this chat offers. truncate_at: the call is cut after that many characters of its
    arguments, at the output limit (finish_reason "length")."""
    def pick(body):
        names = offered(body)
        if "write_file" in names:
            name, args = "write_file", {"path": path, "content": content}
        elif "apply_patch" in names:
            patch = "".join("+" + ln + "\n" for ln in content.splitlines())
            name, args = "apply_patch", {"input": f"*** Begin Patch\n*** Add File: {path}\n{patch}*** End Patch\n"}
        else:
            name, args = "shell", {"command": ["bash", "-lc", f"cat > '{path}' <<'GOLDEN_EOF'\n{content}\nGOLDEN_EOF"]}
        if truncate_at is not None:
            return Truncated(name, json.dumps(args)[:truncate_at])
        return Call(name, args)
    return Do(pick)


def run(cmd: str):
    """Run a shell command with the command tool this chat offers."""
    def pick(body):
        names = offered(body)
        if "exec_command" in names:
            return Call("exec_command", {"cmd": cmd})
        if "shell" in names:
            return Call("shell", {"command": ["bash", "-lc", cmd]})
        if "bash" in names:
            return Call("bash", {"command": cmd})
        return Say("I cannot run commands here.")
    return Do(pick)


def office(tool: str, args: dict):
    """Call one of the office tools (the real MCP server) under its prefixed name."""
    def pick(body):
        names = offered(body)
        name = next((n for n in names if n and n.endswith("__" + tool)), tool)
        return Call(name, args)
    return Do(pick)


def from_captured(data) -> list:
    """Steps from a fixture made by testkit/golden_capture.py (a dict, or the path of its JSON file)."""
    if isinstance(data, (str, bytes)) or hasattr(data, "read_text"):
        import pathlib
        data = json.loads(pathlib.Path(data).read_text(encoding="utf-8"))
    out = []
    for st in data["steps"]:
        if "say" in st:
            out.append(Say(st["say"]))
        elif "cut" in st:
            out.append(Truncated(st["cut"], st["args_prefix"]))
        else:
            out.append(Call(st["call"], st["args"], st.get("text", "")))
    return out
