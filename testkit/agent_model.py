"""An agent is the model: a local server that speaks as the gateway does, writes each request into a folder and waits for
an answer. The whole app runs for real, with a strong writer, and nothing is paid. It tests the app, not the default model,
so nothing made with it is a live result ("model": "agent" in everything it writes). docs/plan/finance/how_to_answer.md.

    python testkit/agent_model.py serve --port 20400 --dir DIR     the server (testkit/finance_case.py starts it itself)
    python testkit/agent_model.py next DIR [--wait 90]             the request that waits longest: what is new in it
    python testkit/agent_model.py answer DIR 12 --text "..."       answer number 12 with words
    python testkit/agent_model.py answer DIR 12 --file reply.md    the same from a file
    python testkit/agent_model.py answer DIR 12 --calls c.json     with tool calls: {"name": .., "arguments": {..}} or a list,
                                                                   or {"text": "..", "calls": [..]}. {"$file": "/x"} as a value
                                                                   is replaced by the text of that file
    python testkit/agent_model.py status DIR                       what waits, and how many calls there were for what

answer waits for the next request and prints it too, unless --quiet. A call with a tool or a field the request does not
have is refused here, before the app sees it; --as-is sends it.

DIR/0012/new.md is what next prints: what this request adds to the last one of the same talk. DIR/0012/request.json is
all of it, DIR/0012/part-NN.md each long part in full, DIR/0012/*.png the pictures. DIR/texts holds each system text and
each list of tools once. DIR/calls.jsonl has one line for each answered call.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import select
import socket
import sys
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PING_S = 5                               # a keep-alive this often while a streamed answer is awaited
SHOW, SHOW_SYSTEM = 6000, 9000           # the characters of one part that new.md shows; the rest is in its own file
MODELS = ("deepseek-v4.1-flash", "deepseek-v4.1", "z-ai/glm-5", "openai/gpt-5.1", "openai/gpt-5.1-mini", "qwen/qwen3-coder")
_LONG = "21600"
# The app's own waits for a model, which an agent that reads a page before it answers would run into. All of them are
# settings the app already has; the runner puts them in the environment of the app it starts.
PATIENT = {**dict.fromkeys(("MH_AGENT_FIRST_BYTE_S", "MH_AGENT_IDLE_S", "MH_LOCAL_FIRST_BYTE_S", "MH_LOCAL_IDLE_S", "MH_STREAM_FIRST_S",
                            "MH_STREAM_IDLE_S", "MH_DECK_READ_WAIT_S", "MH_ANALYSIS_S", "MH_DOSSIER_SECONDS", "MH_RESEARCH_TURN_S",
                            "MH_ROUTER_HINT_S", "MH_CLASSIFY_TIMEOUT", "MH_STYLE_TIMEOUT", "OFFICE_CALL_HANG_S",
                            "OFFICE_STAGE_HANG_S"), _LONG),
           "MH_AGENT_SILENT_S": "0", "MH_STALL_S": "0", "MH_DECK_CALL_S": "0", "MH_DECK_CAPS": "0"}   # 0: no limit
# What a call is for, from the id the app sends with it (X-Harness-Task-Id). First match wins; anything else keeps the
# last word of its id, so a new step of the app shows up under its own name.
PURPOSES = tuple((re.compile(rx), what) for rx, what in (
    (r"hclassify|^router", "choose how to work"), (r"style_sample", "learn the writing style"), (r"^compact", "shorten the chat"),
    (r"^(?:learn|self_learn|portrait|memory-file|context-import)", "memory"), (r"file-review", "second look at a file"),
    (r"-research|-dossier|^grid", "research"), (r"-story", "deck: storyline"), (r"-sb\d", "deck: review of the storyline"),
    (r"-(?:panel|review|layout|reader)", "deck: review of the slides"), (r"-clarity", "deck: clearer words"),
    (r"-claims|^claims", "check the claims"), (r"-consistency", "deck: figures that disagree"), (r"-intent", "deck: read the request"),
    (r"-tidy|-fix\d", "deck: correct the slides"), (r"-code|-c\d", "deck: write the slides"), (r"-(?:inputs|target|deal-inputs|peers)$", "workbook: inputs"),
    (r"^(?:valuation|dcf)", "valuation")))


def purpose(task: str, body: dict) -> str:
    if re.match(r"\d{8}-\d{6}-", task or ""):                # the chat's own id
        return "chat" if body.get("tools") else "side question of the chat"
    for rx, what in PURPOSES:
        if rx.search(task or ""):
            return what
    m = re.search(r"([a-z]{3,})\d*$", task or "")
    return m[1] if m else "side question"


# ------------------------------------------------------------------------------------------------ the request, readable
def _text(content) -> str:
    """A message's words. Pictures become a line that says where the file is (put there by _pictures)."""
    if isinstance(content, list):
        return "\n".join(p.get("text") or "" if p.get("type") == "text" else f"[picture: {p.get('file') or p.get('type')}]"
                         for p in content if isinstance(p, dict))
    return "" if content is None else str(content)


def _sha(o) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def _pictures(messages: list, box: Path) -> list:
    """The messages with each embedded picture written to a file and named instead of its base64."""
    out, n = [], 0
    for m in messages:
        parts = m.get("content")
        if isinstance(parts, list):
            new = []
            for p in parts:
                url = (p.get("image_url") or {}).get("url") if isinstance(p, dict) and isinstance(p.get("image_url"), dict) else ""
                got = re.match(r"data:image/(\w+)[^,]*;base64,(.+)", url or "", re.DOTALL)
                if got:
                    n += 1
                    f = box / f"picture-{n:02d}.{got[1].replace('jpeg', 'jpg')}"
                    f.write_bytes(base64.b64decode(got[2]))
                    p = {"type": "picture", "file": str(f), "sha": _sha(got[2])}
                new.append(p)
            m = {**m, "content": new}
        out.append(m)
    return out


def _same(m: dict) -> str:
    """What makes two messages the same message: not the place its pictures were written to."""
    c = m.get("content")
    if isinstance(c, list):
        c = [{k: v for k, v in p.items() if k != "file"} for p in c if isinstance(p, dict)]
    return _sha({k: v for k, v in {**m, "content": c}.items() if k in ("role", "content", "tool_calls", "tool_call_id") and v})


def _field(name: str, s: dict, must) -> str:
    kind = s.get("type") or ("one of" if s.get("anyOf") or s.get("oneOf") else "")
    kind = "/".join(kind) if isinstance(kind, list) else kind
    inner = s.get("items") if kind == "array" and isinstance(s.get("items"), dict) else s
    if inner.get("properties"):
        kind += " {" + ", ".join(_field(k, v, inner.get("required") or []) for k, v in inner["properties"].items()) + "}"
    elif s.get("enum"):
        kind = "|".join(map(str, s["enum"]))
    return f"{name}{'*' if name in must else ''}: {kind}"


def tools_text(tools: list) -> str:
    out = ["Tools of this request. * is required. The full schemas are in the .json beside this file.", ""]
    for t in tools:
        f = t.get("function") or {}
        p = f.get("parameters") or {}
        out += [f"## {f.get('name')}", str(f.get("description") or "").strip(), ""]
        for k, v in (p.get("properties") or {}).items():
            out.append(f"- {_field(k, v, p.get('required') or [])}" + (f" - {v['description']}" if v.get("description") else ""))
        out.append("")
    return "\n".join(out)


class Desk:
    """The folder: numbers the requests, remembers what was shown, writes what is new."""

    def __init__(self, root: Path):
        self.root, self.lock, self.seen = root, threading.Lock(), []
        (root / "texts").mkdir(parents=True, exist_ok=True)
        self.n = max((int(p.name) for p in root.glob("[0-9]*") if p.name.isdigit()), default=0)
        for p in root.glob("[0-9]*/state.json"):               # left from a server that ended: nobody waits for them
            if read(p).get("state") == "waiting":
                write(p, {**read(p), "state": "gone"})

    def take(self, body: dict, task: str) -> tuple[Path, dict]:
        with self.lock:
            self.n += 1
            n = self.n
        box = self.root / f"{n:04d}"
        box.mkdir()
        msgs = _pictures([m for m in body.get("messages") or [] if isinstance(m, dict)], box)
        full = {**body, "messages": msgs}
        write(box / "request.json", full)
        what = purpose(task, body)
        marks = [_same(m) for m in msgs]
        with self.lock:
            best, same = None, 0
            for old in self.seen:
                k = next((i for i, (a, b) in enumerate(zip(marks, old["marks"], strict=False)) if a != b), min(len(marks), len(old["marks"])))
                start = sum(m.get("role") in ("system", "developer") for m in msgs[:k])
                if k > start and k >= same:                    # more than the same system text: the same talk, the latest of them
                    best, same = old, k
            if best is None:                                   # the same step again with other words: its tools are known
                best = next((o for o in reversed(self.seen) if o["task"] == task and o["tools"] == _sha(body.get("tools") or [])), None)
            here = {"n": n, "marks": marks, "task": task, "tools": _sha(body.get("tools") or []),
                    "names": [(t.get("function") or {}).get("name") for t in body.get("tools") or []]}
            self.seen.append(here)
        sent = _chars(full)
        state = {"n": n, "state": "waiting", "model": "agent", "asked_model": body.get("model"), "purpose": what, "task": task,
                 "at": time.time(), "stream": bool(body.get("stream")), "max_tokens": body.get("max_completion_tokens") or body.get("max_tokens"),
                 "tokens_in": sent, "cached": _chars({"messages": msgs[:same]}) if best else 0, "after": best["n"] if best and same else None}
        (box / "new.md").write_text(self.page(box, full, state, best, same), encoding="utf-8")
        write(box / "state.json", state)
        return box, state

    def once(self, kind: str, text: str, more=None) -> tuple[Path, bool]:
        p = self.root / "texts" / f"{kind}-{_sha(text)}.md"
        new = not p.exists()
        if new:
            p.write_text(text, encoding="utf-8")
            if more is not None:
                write(p.with_suffix(".json"), more)
        return p, new

    def page(self, box: Path, full: dict, st: dict, old, same: int) -> str:
        msgs, tools = full["messages"], full.get("tools") or []
        out = [f"# {box.name}  {st['purpose']}", "",
               f"id {st['task'] or '(none)'}, asked of {full.get('model')}, room for {st['max_tokens'] or 'any number of'} tokens. All of it: {box}/request.json"]
        rest = {k: v for k, v in full.items() if k not in ("messages", "tools", "model", "stream", "stream_options", "max_tokens",
                                                           "max_completion_tokens", "prompt_cache_key", "user")}
        if rest:
            out.append(f"Also set: {json.dumps(rest, ensure_ascii=False)[:1500]}")
        if old and same:
            out.append(f"Goes on from {old['n']:04d}: the first {same} messages are the same.")
            if same < len(old["marks"]) - 1:
                out.append(f"The {len(old['marks']) - same} messages after them were changed or taken out since.")
        for i, m in enumerate(msgs[same if old else 0:], same if old else 0):
            role, body = m.get("role"), _text(m.get("content"))
            if role in ("system", "developer"):
                p, new = self.once("system", body)
                out += ["", f"## System text ({len(body):,} characters)" + ("" if new else ", seen before"), f"{p}"]
                if new and len(body) <= SHOW_SYSTEM:
                    out += ["", body]
                elif new:
                    out += ["Read it once, all of it."]
                continue
            calls = [f"{(c.get('function') or {}).get('name')} {(c.get('function') or {}).get('arguments')}" for c in m.get("tool_calls") or []]
            if role == "assistant" and old and same and i == same:                # its own last answer: a reminder is enough
                out += ["", f"## Your answer to {old['n']:04d}", (body.strip()[:300] + "\n" + "\n".join(f"[call] {c[:140]}" for c in calls)).strip()]
                continue
            title = {"user": "From the person or the app", "tool": f"Result of a tool ({m.get('tool_call_id')})", "assistant": "What you said"}.get(role, str(role))
            body = "\n".join([body, *(f"[call] {c}" for c in calls)]).strip()
            if len(body) > SHOW:
                f = box / f"part-{i:02d}.md"
                f.write_text(body, encoding="utf-8")
                cut = SHOW * 2 // 3
                body = f"{body[:cut]}\n[... {len(body) - SHOW:,} characters more, all of it in {f} ...]\n{body[-(SHOW - cut):]}"
            out += ["", f"## {title}", body or "(empty)"]
        if tools:
            p, new = self.once("tools", tools_text(tools), tools)
            names = [(t.get("function") or {}).get("name") for t in tools]
            out += ["", f"## Tools: {len(tools)}, {p}"]
            if new and old and old["names"]:
                add, gone = [x for x in names if x not in old["names"]], [x for x in old["names"] if x not in names]
                out.append(f"Changed since {old['n']:04d}." + (f" New: {', '.join(add)}." if add else "") + (f" Gone: {', '.join(gone)}." if gone else ""))
            elif new:
                out.append(", ".join(names) + ". Read the file once for their fields.")
            else:
                out.append("As before.")
        else:
            out += ["", "## No tools: the answer is words" + (" in the form the system text asks for" if msgs and msgs[0].get("role") == "system" else "")]
        return "\n".join(out) + "\n"


def _chars(body: dict) -> int:
    """Tokens a gateway would report for this request, about. A picture counts 1,000."""
    s = json.dumps([body.get("messages"), body.get("tools") or []], ensure_ascii=False)
    return int(len(s) / 3.5) + 1 + 1000 * s.count('"type": "picture"')


def write(p: Path, o) -> None:
    t = p.with_name(p.name + ".part")
    t.write_text(json.dumps(o, indent=1, ensure_ascii=False), encoding="utf-8")
    t.replace(p)


def read(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------------------ the server
class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, root: Path):
        self.desk = Desk(root)
        super().__init__(("127.0.0.1", port), Handler)
        write(root / "serve.json", {"model": "agent", "port": self.server_address[1], "pid": os.getpid()})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code: int, o) -> None:
        out = json.dumps(o, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        if not self.path.rstrip("/").endswith("/models"):
            return self._json(404, {"error": {"message": "not here"}})
        self._json(200, {"object": "list", "served_by": "agent",
                         "data": [{"id": m, "object": "model", "owned_by": "agent", "context_length": 131072} for m in MODELS]})

    def _left(self) -> bool:
        """The app hung up: Stop, or a time limit of its own."""
        try:
            r, _, _ = select.select([self.connection], [], [], 0)
            return bool(r) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.path.rstrip("/").endswith("/chat/completions"):          # the app asks a local server if it is Ollama
            return self._json(404, {"error": {"message": "not here"}})
        if (body.get("max_tokens") or 99) <= 1:                  # "are you there": not a question for the agent
            return self._json(200, _reply({"text": "ok"}, {"tokens_in": 1, "cached": 0}))
        box, st = self.server.desk.take(body, self.headers.get("X-Harness-Task-Id") or "")
        noted = []

        def note(state: str, out: dict | None = None) -> None:
            """The call goes on record once, before the app has the last of its answer: who reads the record then finds it."""
            if noted:
                return
            noted.append(state)
            row = {**st, "state": state, "seconds": round(time.time() - st["at"], 1), "tokens_out": (out or {}).get("usage", {}).get("completion_tokens", 0)}
            write(box / "state.json", row)
            with self.server.desk.lock, open(self.server.desk.root / "calls.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        try:
            if st["stream"]:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
            pinged = time.monotonic()
            while not (box / "answer.json").exists():
                if self._left():
                    raise ConnectionError
                if st["stream"] and time.monotonic() - pinged >= PING_S:
                    pinged = time.monotonic()
                    self.wfile.write(b": the agent is thinking\n\n")
                    self.wfile.flush()
                time.sleep(0.1)
            ans = read(box / "answer.json")
            out = _reply(ans, st)
            if st["stream"]:
                self._stream(out, lambda: note("answered", out))
            else:
                note("answered", out)
                self._json(200, out)
        except OSError:
            note("gone")

    def _stream(self, out: dict, note) -> None:
        def ev(d):
            self.wfile.write(b"data: " + json.dumps(d, ensure_ascii=False).encode() + b"\n\n")
            self.wfile.flush()
        ch = out["choices"][0]
        for w in re.findall(r"\s*\S+(?:\s+$)?|\s+", ch["message"].get("content") or ""):
            ev({"id": out["id"], "choices": [{"index": 0, "delta": {"content": w}}]})
        for i, c in enumerate(ch["message"].get("tool_calls") or []):
            ev({"id": out["id"], "choices": [{"index": 0, "delta": {"tool_calls": [{"index": i, **c}]}}]})
        ev({"id": out["id"], "choices": [{"index": 0, "delta": {}, "finish_reason": ch["finish_reason"]}]})
        ev({"id": out["id"], "choices": [], "usage": out["usage"]})
        note()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def _reply(ans: dict, st: dict) -> dict:
    calls = [{"id": f"call_{time.time_ns()}_{i}", "type": "function",
              "function": {"name": c["name"], "arguments": c["arguments"] if isinstance(c["arguments"], str) else json.dumps(c["arguments"], ensure_ascii=False)}}
             for i, c in enumerate(ans.get("calls") or [])]
    msg = {"role": "assistant", "content": ans.get("text") or (None if calls else "")}
    if calls:
        msg["tool_calls"] = calls
    out = int(len(json.dumps(msg, ensure_ascii=False)) / 3.5) + 1
    return {"id": f"agent-{st.get('n', 0)}", "object": "chat.completion", "model": "agent",
            "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": st["tokens_in"], "completion_tokens": out, "total_tokens": st["tokens_in"] + out,
                      "prompt_tokens_details": {"cached_tokens": st["cached"]}}}


# --------------------------------------------------------------------------------------------------- the answering agent
def waiting(root: Path) -> list[dict]:
    got = [read(p) for p in sorted(root.glob("[0-9]*/state.json"))]
    return [s for s in got if s.get("state") == "waiting" and not (root / f"{s['n']:04d}" / "answer.json").exists()]


def show_next(root: Path, wait: float) -> int:
    end = time.time() + wait
    while True:
        w = waiting(root)
        if w:
            print((root / f"{w[0]['n']:04d}" / "new.md").read_text(encoding="utf-8"))
            if w[1:]:
                print("Also waiting: " + ", ".join(f"{s['n']} {s['purpose']}" for s in w[1:]))
            return 0
        done = read(root / "done.json")
        if done:                                             # written by finance_case.py when the case has ended
            print(f"The case is finished. {done.get('said', '')}")
            return 3
        if time.time() >= end:
            print("Nothing is waiting. The app is working, or it is done: run next again, or status.")
            return 1
        time.sleep(0.2)


def _files_in(o):
    if isinstance(o, dict):
        return Path(o["$file"]).read_text(encoding="utf-8") if set(o) == {"$file"} else {k: _files_in(v) for k, v in o.items()}
    return [_files_in(v) for v in o] if isinstance(o, list) else o


def wrong(calls: list, tools: list) -> list[str]:
    """Slips of the answering agent that a real model does not make: a tool or a field that is not in the request."""
    have, bad = {(t.get("function") or {}).get("name"): (t["function"].get("parameters") or {}) for t in tools}, []
    for c in calls:
        p = have.get(c.get("name"))
        if p is None:
            bad.append(f"there is no tool {c.get('name')!r} here. There are: {', '.join(map(str, have)) or 'none'}")
        elif isinstance(c.get("arguments"), dict):
            props = p.get("properties") or {}
            bad += [f"{c['name']}: {k!r} is required" for k in p.get("required") or [] if k not in c["arguments"]]
            bad += [f"{c['name']}: there is no field {k!r}. There are: {', '.join(props)}" for k in c["arguments"] if props and k not in props]
        else:
            bad.append(f"{c['name']}: arguments must be an object")
    return bad


def answer(root: Path, n: int, text: str = "", calls=None, as_is: bool = False) -> list[str]:
    """Puts the answer down; returns what is wrong with it instead, if something is."""
    box = root / f"{n:04d}"
    st = read(box / "state.json")
    if st.get("state") != "waiting" or (box / "answer.json").exists():
        return [f"{n} is not waiting for an answer ({'answered' if (box / 'answer.json').exists() else st.get('state') or 'no such request'})"]
    if isinstance(calls, dict) and "calls" in calls:
        text, calls = calls.get("text") or text, calls["calls"]
    calls = _files_in([calls] if isinstance(calls, dict) else calls or [])
    bad = [] if as_is else wrong(calls, read(box / "request.json").get("tools") or [])
    if not text and not calls and not as_is:
        bad.append("the answer is empty")
    if not bad:
        write(box / "answer.json", {"text": text, "calls": calls})
        room = st.get("max_tokens")
        if room and len(json.dumps([text, calls], ensure_ascii=False)) / 3.5 > room:
            print(f"Sent. Longer than the {room} tokens this request leaves room for: a real model would have been cut off.", file=sys.stderr)
    return bad


def by_purpose(root: Path) -> dict:
    p = root / "calls.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    out = Counter(r["purpose"] + ("" if r["state"] == "answered" else " (the app gave up waiting)") for r in rows)
    return dict(out.most_common())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, required=True)
    s.add_argument("--dir", type=Path, required=True)
    for name in ("next", "answer", "status"):
        s = sub.add_parser(name)
        s.add_argument("dir", type=Path)
        if name != "status":
            s.add_argument("--wait", type=float, default=90)
        if name == "answer":
            s.add_argument("n", type=int)
            s.add_argument("--text", default="")
            s.add_argument("--file", type=Path)
            s.add_argument("--calls", type=Path)
            s.add_argument("--as-is", action="store_true")
            s.add_argument("--quiet", action="store_true", help="don't wait for the next request")
    a = ap.parse_args(argv)
    if a.do == "serve":
        srv = Server(a.port, a.dir)
        print(f"The agent is the model on http://127.0.0.1:{a.port}/v1, requests in {a.dir}", flush=True)
        srv.serve_forever()
    if a.do == "next":
        return show_next(a.dir, a.wait)
    if a.do == "status":
        print("Waiting: " + (", ".join(f"{s['n']} {s['purpose']} ({time.time() - s['at']:.0f} s)" for s in waiting(a.dir)) or "nothing"))
        print("Calls: " + (", ".join(f"{k} {v}" for k, v in by_purpose(a.dir).items()) or "none yet"))
        return 0
    text = a.file.read_text(encoding="utf-8") if a.file else a.text
    bad = answer(a.dir, a.n, text, json.loads(a.calls.read_text(encoding="utf-8")) if a.calls else None, a.as_is)
    if bad:
        print("Not sent: " + "\n          ".join(bad))
        return 2
    print(f"Sent {a.n}.\n")
    if a.quiet:
        return 0
    time.sleep(0.5)
    return show_next(a.dir, a.wait)


if __name__ == "__main__":
    sys.exit(main())
