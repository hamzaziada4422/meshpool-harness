"""One ask of each kind through the real app, against a model scripted on this computer: how many model calls it
takes, what every call carries, who starts it and how long the app itself takes. No paid calls, nothing leaves this
computer.

    python3 testkit/ask_budget.py                      a table, every kind three times (median), 3 minutes
    python3 testkit/ask_budget.py --json out.json      the same, and every call as JSON
    python3 testkit/ask_budget.py --check              every kind once, 1 minute; exit 1 when a kind is over LIMITS
    python3 testkit/ask_budget.py memo workbook        only these kinds
    python3 testkit/ask_budget.py memo --dump DIR      also write every request the app sent, to read

The scripted model does what a careful model does with the tools it is given: it calls the right one with full, real
content (ask_budget_model.py), corrects what the app asks it to correct once, and stops. Rounds on top of that are the app's. The brief is
docs/plan/look/MESHPOOL_LOOK_AND_QUALITY.md, section 4.2; the numbers before the work are in
docs/plan/look/baseline/."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import site
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

R = Path(__file__).resolve().parents[1]
APP = R / "app"
sys.path.insert(0, str(R / "testkit"))
import ask_budget_model as M  # noqa: E402

KEY = "test-key-1234"

# What a kind may cost. calls: every model call until the answer is done, reviewers included. after: calls once the
# answer is there (the chat's one-line summary). fixed: tokens of instructions plus tool list, the largest of the main
# model's calls. all_fixed: the same added up over every call of the ask. Lower a line when a change earns it.
LIMITS = {
    "question": {"calls": 1, "after": 1, "fixed": 3371, "all_fixed": 3413},
    "rewrite": {"calls": 1, "after": 1, "fixed": 3371, "all_fixed": 3413},
    "translation": {"calls": 1, "after": 1, "fixed": 3371, "all_fixed": 3413},
    "zip": {"calls": 2, "after": 1, "fixed": 3371, "all_fixed": 6784},
    "rename": {"calls": 3, "after": 1, "fixed": 3371, "all_fixed": 7658},
    "convert": {"calls": 3, "after": 1, "fixed": 5788, "all_fixed": 12492},
    "invite": {"calls": 2, "after": 1, "fixed": 3371, "all_fixed": 6784},
    "chart": {"calls": 3, "after": 1, "fixed": 3371, "all_fixed": 7658},
    "memo": {"calls": 7, "after": 1, "fixed": 8902, "all_fixed": 28258},
    "change": {"calls": 3, "after": 1, "fixed": 8902, "all_fixed": 18720},
    "later question": {"calls": 1, "after": 1, "fixed": 8902, "all_fixed": 8944},
    "letter": {"calls": 3, "after": 1, "fixed": 5788, "all_fixed": 12492},
    "workbook": {"calls": 6, "after": 1, "fixed": 8902, "all_fixed": 45426},
    "report": {"calls": 8, "after": 1, "fixed": 8902, "all_fixed": 45666},
    "deck": {"calls": 29, "after": 1, "fixed": 8902, "all_fixed": 272951},
}
SPARE = 1.02          # tool descriptions name counts of this install (layouts, icons), so a few characters may differ



# ---------------------------------------------------------------- who started a call
# Put into the app's own Python (a throwaway environment, so the office tools' processes have it too): every model
# request carries the functions that led to it, across threads. The product code is not touched.
HOOK = """
import http.client, json, os, sys, threading
APP = %r
def _frames(f):
    out, info = [], {}
    while f is not None:
        fn = f.f_code.co_filename
        if fn.startswith(APP):
            out.append([fn[len(APP) + 1:], f.f_lineno, f.f_code.co_name])
            if fn.endswith("core/client.py") and f.f_code.co_name == "_send":
                info = {k: str(f.f_locals.get(k) or "") for k in ("task_id", "role")}
        f = f.f_back
    return out, info
_start = threading.Thread.start
def start(self):
    try:
        self._ask_from = _frames(sys._getframe(1))[0] + getattr(threading.current_thread(), "_ask_from", [])[:40]
    except Exception:
        pass
    return _start(self)
threading.Thread.start = start
_put = http.client.HTTPConnection.putrequest
def putrequest(self, method, url, *a, **k):
    r = _put(self, method, url, *a, **k)
    if method == "POST" and url.endswith("/chat/completions"):
        st, info = _frames(sys._getframe(1))
        st += getattr(threading.current_thread(), "_ask_from", [])
        self.putheader("X-Ask", json.dumps({"stack": st[:60], **info}))
    return r
http.client.HTTPConnection.putrequest = putrequest
"""


def _python(at: Path) -> Path:
    """A throwaway Python environment with this one's packages and HOOK in it."""
    lib = at / "lib" / f"python3.{sys.version_info[1]}" / "site-packages"
    lib.mkdir(parents=True)
    (at / "bin").mkdir()
    real = os.path.realpath(sys.executable)
    for n in ("python", "python3"):
        (at / "bin" / n).symlink_to(real)
    (at / "pyvenv.cfg").write_text(f"home = {os.path.dirname(real)}\ninclude-system-site-packages = false\n")
    (lib / "ask_budget_hook.py").write_text(HOOK % str(APP))
    (lib / "ask_budget.pth").write_text("import site; " + "; ".join(
        f"site.addsitedir({p!r})" for p in site.getsitepackages()) + "\nimport ask_budget_hook\n")
    return at / "bin" / "python"


PLUMBING = ("meshpool_harness/core/", "engines/forge/timeline.py", "meshpool_harness/heartbeat.py")
SENDING = {"do_open", "_urlopen", "_post", "_post_slotted", "run", "_wait", "_chat_call_raw", "_chat_call", "_chat",
           "_aux_complete", "_call", "_json_call"}


def _starter(stack: list) -> tuple[str, str]:
    """(the function that asks for this call, the ones that led to it), as "name file:line"."""
    own = [f for f in stack if not f[0].startswith(PLUMBING) and f[2] not in SENDING]
    say = [f"{n} {f}:{ln}" for f, ln, n in own]
    led = []
    for (f, _, _), x in zip(own[1:], say[1:]):
        if f not in [y.split()[-1].rsplit(":", 1)[0] for y in led] and f != own[0][0]:
            led.append(x)
    return (say[0] if say else "?"), " < ".join(led[:3])


# Why the main model is asked again: words in the last message of the request, what it means, and the line of code that
# writes those words (looked up in today's source, so the line number stays right).
WHY = [
    ("Not run: in this chat, a Word", "the app refused the command: it takes a new file for one the user has",
     "a Word, Excel or PowerPoint file the user has is changed with", "agent/core.py"),
    ("Not run:", "the app refused the command", "files are read with {reader}", "agent/core.py"),
    ("check of this document fails", "the document tool's own rules send the text back", "check of this document fails",
     "agent/office_mcp_server.py"),
    ("Before you finish (round", "the end-of-turn file check sends it back", "Before you finish (round", "office_finish.py"),
    ("no such file exists on disk", "the app finds no file with the name in the answer", "but no such file exists on disk",
     "agent/core.py"),
    ("slides asked for", "the app counts the slides", "slides asked for, save it and check again", "agent/core.py"),
    ("Still working: the", "the build is still running after 30 seconds: the model has to ask again", "Still working: the",
     "agent/office_jobs.py"),
]


def _why(last: dict, first: bool) -> str:
    if first:
        return "the person's message"
    t = M.text_of(last)
    for words, what, needle, name in WHY:
        if words in t:
            p = APP / "meshpool_harness" / name
            n = next((i for i, x in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if needle in x), 0)
            return f"{what} ({name}:{n})"
    return "reads a tool's result" if last["role"] == "tool" else "a message from the app: " + t[:80].replace("\n", " ")


def _role(trace: dict, tools: int) -> str:
    task, files = trace.get("task_id") or "", [f[0] for f in trace.get("stack") or []]
    if "slides-" in task:
        return "deck " + re.sub(r"[-\d.]+.*$", "", re.sub(r"^c[\d.]+(-tidy)?$", lambda m: "tidy" if m[1] else "slide",
                                                               task.split("slides-")[-1]))
    known = {"clarity-doc": "proofreader", "md-review": "banker", "chat-summary": "chat summary"}
    if task:
        return known.get(task, task)
    if any(f.endswith("lookreview.py") for f in files):
        return "reviewer"
    return "main" if tools else "main without tools"


# ---------------------------------------------------------------- the model's side of the wire
class Model:
    def __init__(self):
        self.calls: list[dict] = []
        owner = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, o, code=200):
                b = json.dumps(o).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self._json({"object": "list", "data": [{"id": "deepseek-v4.1-flash", "object": "model",
                                                       "owned_by": "deepseek", "context_length": 131072}]}
                           if self.path.endswith("/models") else {}, 200 if self.path.endswith("/models") else 404)

            def do_POST(self):
                t = time.time()
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "messages" not in body:
                    return self._json({"error": {"message": "not here"}}, 404)
                trace = json.loads(self.headers.get("X-Ask") or "{}")
                c = {"t": t, "end": 0.0, "body": body, "trace": trace}
                owner.calls.append(c)
                try:
                    kind, *rest = M.reply(body, trace)
                except Exception as e:  # noqa: BLE001 - said in the table, never a hung run
                    M.UNKNOWN.append(f"{trace.get('task_id') or 'main'}: the script failed, {type(e).__name__}: {e}")
                    kind, rest = "text", ["Done."]
                c["does"] = rest[0].rsplit("__", 1)[-1] if kind == "tool" else "answers"
                self._answer(body, kind, rest)
                c["end"] = time.time()

            def _answer(self, body, kind, rest):
                args = json.dumps(rest[1], ensure_ascii=False) if kind == "tool" else ""
                call = {"id": f"call_{time.time_ns()}", "type": "function",
                        "function": {"name": rest[0], "arguments": args}}
                msg = {"role": "assistant", "content": None, "tool_calls": [call]} if kind == "tool" else \
                    {"role": "assistant", "content": rest[0]}
                sent = int(len(json.dumps([body.get("messages"), body.get("tools") or []])) / 3.5)
                usage = {"prompt_tokens": sent, "completion_tokens": len(json.dumps(msg)) // 4,
                         "prompt_tokens_details": {"cached_tokens": 0}}
                end = "tool_calls" if kind == "tool" else "stop"
                if not body.get("stream"):
                    return self._json({"id": "x", "model": body["model"], "usage": usage, "choices": [
                        {"index": 0, "message": msg, "finish_reason": end}]})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()

                def ev(delta=None, **more):
                    d = {"id": "x", "model": body["model"], "choices": [] if delta is None else [
                        {"index": 0, "delta": delta, **more}]}
                    self.wfile.write(b"data: " + json.dumps({**d, **({} if delta is not None else more)}).encode() + b"\n\n")
                    self.wfile.flush()
                if kind == "tool":
                    ev({"tool_calls": [{"index": 0, **call, "function": {"name": rest[0], "arguments": ""}}]})
                    for k in range(0, len(args), 60):
                        ev({"tool_calls": [{"index": 0, "function": {"arguments": args[k:k + 60]}}]})
                else:
                    for w in re.findall(r"\S+\s*", rest[0]):
                        ev({"content": w})
                ev({}, finish_reason=end)
                ev(usage=usage)
                self.wfile.write(b"data: [DONE]\n\n")
                self.close_connection = True

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


# ---------------------------------------------------------------- the app's side
def _env(home: Path) -> dict:
    """This environment without anybody's keys, accounts or settings, and with no way out of this computer
    (testkit/no_paid_calls.sh does the same for shell scripts)."""
    mine = re.compile(r"^(CLAUDE_|CLAUDECODE$|ANTHROPIC_|OPENAI_|CODEX_|AWS_|GH_|GITHUB_|GOOGLE_|AZURE_|GEMINI_|DEEPSEEK_|"
                      r"MESHPOOL_|MH_)")
    env = {k: v for k, v in os.environ.items() if not mine.match(k)}
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env[k] = env[k.lower()] = "http://127.0.0.1:9"
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost,::1"
    env.update(MESHPOOL_HOME=str(home), HOME=str(home / "user"), MESHPOOL_PRINT_LAUNCH_URL="1", MH_UI_OPEN_PAGE="1",
               MH_BROWSER_HEADLESS="1", MH_ALLOW_SYSTEM_SOFFICE="1", MH_FETCH_LOGOS="0")
    return env


class App:
    """One real app on a throwaway home, with its own model."""

    def __init__(self, work: Path):
        self.model, self.work = Model(), work
        home = work / "home"
        (home / "user").mkdir(parents=True)
        (home / "meshpool.config").write_text(
            f"MESHPOOL_BASE_URL=http://127.0.0.1:{self.model.port}/v1\nMESHPOOL_API_KEY={KEY}\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.base, self.home = f"http://127.0.0.1:{port}", home
        self.log = open(work / "app.log", "w")
        self.proc = subprocess.Popen(
            [str(_python(work / "python")), "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"],
            cwd=str(APP), env=_env(home), stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        from ui_token import token
        for _ in range(240):
            try:
                urllib.request.urlopen(self.base + "/", timeout=2)
                break
            except Exception:  # noqa: BLE001 - not up yet
                if self.proc.poll() is not None:
                    raise SystemExit("The app did not start:\n" + (work / "app.log").read_text()[-2000:]) from None
                time.sleep(0.25)
        self.token = token(self.base)

    def close(self):
        """This app and the office tools it started, by its own process group."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, sig)
                self.proc.wait(10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
        self.model.srv.shutdown()
        self.log.close()

    def api(self, path, body=None):
        r = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                   headers={"X-Meshpool-Token": self.token, "Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(r, timeout=300).read() or b"{}")

    def ask(self, chat: str, text: str, limit: float = 400) -> dict:
        """Send it as the page does, follow the chat's event stream, say yes to what it asks, wait until it is quiet."""
        since = self.api(f"/api/agent/{chat}?since=0")["total"]
        n0, t0 = len(self.model.calls), time.time()
        self.api(f"/api/agent/{chat}/send", {"text": text, "images": [], "files": [], "since": 1e9})
        events, idle, state, asked = [], 0.0, "", 0
        while time.time() - t0 < limit and not idle:
            r = urllib.request.Request(f"{self.base}/api/agent/{chat}/events?since={since}&t={self.token}")
            with urllib.request.urlopen(r, timeout=60) as f:
                for line in f:
                    if not line.startswith(b"data: {\"id\"") and b'"events"' not in line:
                        continue
                    v = json.loads(line[6:])
                    events += v.get("events") or []
                    since, state = v["total"], v["state"]
                    for e in v.get("events") or []:
                        if e.get("type") == "approval":
                            asked += 1
                            self.api(f"/api/agent/{chat}/answer", {"id": e["id"], "decision": "yes", "since": 1e9})
                    if state in ("idle", "error"):
                        idle = time.time()
                        break
        while True:                                       # what runs after the answer: the chat's summary
            n = len(self.model.calls)
            time.sleep(1.0)
            if n == len(self.model.calls) and all(c["end"] for c in self.model.calls):
                break
        return {"events": events, "calls": self.model.calls[n0:], "t0": t0, "idle": idle or time.time(), "state": state,
                "approvals": asked}


def _tokens(chars: int) -> int:
    return round(chars / 4)


def _union(spans) -> float:
    total = end = 0.0
    for a, b in sorted(spans):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def measure(got: dict, ask: str, before: dict) -> dict:
    """What one ask cost. before: the last call of each role in this chat, to see whether a provider's cache can hold."""
    rows = []
    for c in got["calls"]:
        ms, tools = c["body"]["messages"], c["body"].get("tools") or []
        system = M.text_of(ms[0]) if ms[0]["role"] == "system" else ""
        listing = json.dumps(tools, ensure_ascii=False) if tools else ""
        role = _role(c["trace"], len(tools))
        fixed = hashlib.sha256((system + "\0" + listing).encode()).hexdigest()
        old = before.get(role)
        starter, led = _starter(c["trace"].get("stack") or [])
        main = role.startswith("main")
        users = [i for i, m in enumerate(ms) if m["role"] == "user"]
        first = main and ms[-1]["role"] == "user" and M.text_of(ms[-1]).startswith(ask)
        rows.append({
            "role": role, "model": c["body"].get("model"), "after_answer": c["t"] > got["idle"] or role == "chat summary",
            "system_chars": len(system), "system_tokens": _tokens(len(system)),
            "tools": len(tools), "tools_chars": len(listing), "tools_tokens": _tokens(len(listing)),
            "tool_names": [x["function"]["name"].replace("mcp__meshpool-", "") for x in tools],
            "all_tokens": _tokens(len(system) + len(listing) + sum(
                len(M.text_of(m)) + len(json.dumps(m.get("tool_calls") or "")) for m in ms[1:])),
            "pictures": sum(isinstance(m.get("content"), list) and sum(p.get("type") == "image_url" for p in m["content"])
                            for m in ms),
            "same_fixed_text_as_before": None if old is None else old[0] == fixed,
            "carries_on_from_before": None if old is None else ms[:len(old[1])] == old[1],
            "at": round(c["t"] - got["t0"], 3), "seconds": round(c["end"] - c["t"], 3), "does": c.get("does"),
            "started_by": starter, "led_by": led, "why": _why(ms[-1], first) if main else "",
            "note_tokens": _tokens(len(M.text_of(ms[users[-1]])) - len(ask)) if first else 0})
        before[role] = (fixed, ms)
    ev, t0 = got["events"], got["t0"]

    def first_at(*types):
        return next((round(e["t"] - t0, 3) for e in ev if e.get("type") in types and e.get("t", 0) >= t0
                     and not str(e.get("text") or "").startswith("context ")), None)
    asked = [r for r in rows if not r["after_answer"]]
    main = [r for r in rows if r["role"].startswith("main")]
    total = got["idle"] - t0
    model_s = _union((c["t"], c["end"]) for c in got["calls"] if c["t"] < got["idle"])
    return {
        "calls": len(asked), "after": len(rows) - len(asked), "main_calls": len(main),
        "tools": max((r["tools"] for r in main), default=0),
        "system_tokens": max((r["system_tokens"] for r in main), default=0),
        "tools_tokens": max((r["tools_tokens"] for r in main), default=0),
        "fixed": max((r["system_tokens"] + r["tools_tokens"] for r in main), default=0),
        "note_tokens": max((r["note_tokens"] for r in rows), default=0),
        "all_fixed": sum(r["system_tokens"] + r["tools_tokens"] for r in rows),
        "all_sent": sum(r["all_tokens"] for r in rows),
        "cache_holds": all(r["same_fixed_text_as_before"] is not False and r["carries_on_from_before"] is not False
                           for r in main),
        "before_first_call_s": rows[0]["at"] if rows else None,
        "first_sign_s": first_at("job_stage", "status", "text_delta", "tool_start", "approval", "assistant"),
        "first_word_or_step_s": first_at("text_delta", "tool_start", "approval", "assistant"),
        "total_s": round(total, 3), "app_s": round(total - model_s, 3), "approvals": got["approvals"],
        "state": got["state"], "rows": rows}


def run_chat(app: App, files, says, kinds, dump: Path | None = None) -> dict:
    """One chat from its first message to the last one wanted: {kind: numbers}."""
    folder = ""
    if files:
        d = Path(tempfile.mkdtemp(prefix="folder-", dir=app.work))
        files(d)
        folder = str(d)
        app.api("/api/projects", {"action": "add", "path": folder})
    last = max(i for i, s in enumerate(says) if s[0] in kinds)
    t = time.time()
    v = app.api("/api/agent", {"workdir": folder, "project_id": "", "harness": "meshpool-auto", "task": says[0][1]})
    made, out, before = round(time.time() - t, 3), {}, {}
    where = Path(folder or v["workdir"])
    for i, (kind, ask, _, wanted) in enumerate(says[:last + 1]):
        got = app.ask(v["id"], ask)
        m = measure(got, ask, before)
        m.update(kind=kind, ask=ask, agent=v["harness"]["id"], make_chat_s=made if i == 0 else 0.0,
                 file_ok=not wanted or (where / wanted).is_file())
        if dump:
            for n, c in enumerate(got["calls"], 1):
                p = dump / kind.replace(" ", "-") / f"{n:02d}-{m['rows'][n - 1]['role'].replace(' ', '-')}.json"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(c["body"], indent=1, ensure_ascii=False), encoding="utf-8")
        if kind in kinds:
            out[kind] = m
    return out


def run_all(kinds: list[str], times: int, dump: Path | None = None) -> dict:
    """{kind: [numbers of each time]}. The deck has an app of its own beside the others: it is mostly LibreOffice."""
    work, got, lock, errors = Path(tempfile.mkdtemp(prefix="ask-budget-")), {k: [] for k in kinds}, threading.Lock(), []
    chats = [(f, s) for f, s in M.CHATS if any(x[0] in kinds for x in s)]
    lanes = [[c for c in chats if c[1][0][0] != "deck"], [c for c in chats if c[1][0][0] == "deck"]]

    def lane(name, mine):
        try:
            for n in range(times):            # an app of its own each time: a name used before is saved as "... v2"
                app = App(work / f"{name}-{n}")
                try:
                    run_chat(app, *M.CHATS[1], [M.CHATS[1][1][0][0]])    # the app's first chat starts things up: not counted
                    for files, says in mine:
                        r = run_chat(app, files, says, kinds, dump if n == 0 else None)
                        with lock:
                            for k, m in r.items():
                                got[k].append(m)
                finally:
                    app.close()
        except BaseException as e:  # noqa: BLE001 - told by the caller
            errors.append(f"{name}: {type(e).__name__}: {e}")
    ts = [threading.Thread(target=lane, args=(f"app{i}", mine)) for i, mine in enumerate(lanes) if mine]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    shutil.rmtree(work, ignore_errors=True)
    if errors:
        raise SystemExit("The run stopped: " + "; ".join(errors))
    return got


TIMES = ("before_first_call_s", "first_sign_s", "first_word_or_step_s", "total_s", "app_s", "make_chat_s")


def middle(runs: list[dict]) -> dict:
    """The run with the middle number of calls, with the median of each time."""
    m = dict(sorted(runs, key=lambda r: (r["calls"], r["all_fixed"]))[len(runs) // 2])
    for k in TIMES:
        v = [r[k] for r in runs if r[k] is not None]
        m[k] = round(statistics.median(v), 3) if v else None
    m["calls_each_time"] = [r["calls"] for r in runs]
    m["total_s_each_time"] = [r["total_s"] for r in runs]
    return m


def table(res: dict) -> str:
    head = ("Kind", "Calls", "Main", "Others", "After", "Tools", "Instr.", "Tool list", "Fixed", "Notes", "All fixed",
            "All sent", "Same", "1st call s", "1st sign s", "1st step s", "App s", "Asks")
    rows = [head, ("---",) + ("---:",) * 17]
    for k, m in res.items():
        others: dict[str, int] = {}
        for r in m["rows"]:
            if not r["role"].startswith("main") and not r["after_answer"]:
                n = "deck steps" if r["role"].startswith("deck") else r["role"]
                others[n] = others.get(n, 0) + 1
        rows.append((k, m["calls"], m["main_calls"], ", ".join(f"{n} {v}" for n, v in others.items()) or "-", m["after"],
                     m["tools"], m["system_tokens"], m["tools_tokens"], m["fixed"], m["note_tokens"], m["all_fixed"],
                     m["all_sent"], "yes" if m["cache_holds"] else "no", f"{m['before_first_call_s']:.2f}",
                     f"{m['first_sign_s'] or 0:.2f}", f"{m['first_word_or_step_s'] or 0:.2f}", f"{m['app_s']:.2f}",
                     m["approvals"]))
    w = [max(len(str(r[i])) for r in rows) for i in range(len(head))]
    return "\n".join("| " + " | ".join(str(c).ljust(w[i]) for i, c in enumerate(r)) + " |" for r in rows)


def causes(res: dict) -> str:
    out = []
    for k, m in res.items():
        out.append(f"\n{k}: \"{m['ask']}\"")
        for n, r in enumerate(m["rows"], 1):
            why = f"{r['why']}; then {r['does']}" if r["why"] else r["does"]
            out.append(f"  {n:>2}. {r['at']:7.2f} s  {r['role']}: {why}\n        {r['started_by']}"
                       + (f"  < {r['led_by']}" if r["led_by"] else ""))
    return "\n".join(out)


def over(k: str, m: dict) -> list[str]:
    lim = LIMITS.get(k)
    if not lim:
        return [f"{k}: no limit in LIMITS"]
    bad = [f"{k}: {name} {m[name]}, the limit is {lim[name]}" for name in ("calls", "after", "fixed", "all_fixed")
           if m[name] > lim[name] * (1 if name in ("calls", "after") else SPARE)]
    return bad


def broken(k: str, m: dict) -> list[str]:
    return ([f"{k}: the file is not there"] if not m["file_ok"] else []) + \
        ([f"{k}: the chat ended as {m['state'] or 'nothing'}"] if m["state"] != "idle" else [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kinds", nargs="*", metavar="KIND", help=", ".join(M.KINDS))
    ap.add_argument("--check", action="store_true", help="exit 1 when a kind goes over LIMITS")
    ap.add_argument("--times", type=int, help="how often each kind runs (3; with --check 1)")
    ap.add_argument("--json", metavar="FILE", help="write every call here")
    ap.add_argument("--causes", action="store_true", help="also say what started each call")
    ap.add_argument("--limits", action="store_true", help="print a LIMITS table with these numbers")
    ap.add_argument("--dump", metavar="DIR", help="write every request of the first time here")
    a = ap.parse_args()
    wrong = [k for k in a.kinds if k not in M.KINDS]
    if wrong:
        ap.error(f"no such kind: {', '.join(wrong)} (there are {', '.join(M.KINDS)})")
    kinds, t = [k for k in M.KINDS if not a.kinds or k in a.kinds], time.time()
    runs = run_all(kinds, a.times or (1 if a.check else 3), Path(a.dump) if a.dump else None)
    res = {k: middle(runs[k]) for k in kinds}
    bad = [x for k in kinds for x in broken(k, res[k])]
    if a.check:                                   # a deck can take a call more or less: over once is run twice more
        again = [k for k in kinds if over(k, res[k])]
        if again and all(k in LIMITS for k in again):
            more = run_all(again, 2)
            res.update({k: middle(runs[k] + more[k]) for k in again})
        bad += [x for k in kinds for x in over(k, res[k])]
    print(table(res))
    if a.causes:
        print(causes(res))
    if a.limits:
        print("LIMITS = {")
        for k in kinds:
            print(f"    {k!r}: " + json.dumps({n: max(r[n] for r in runs[k]) for n in (
                "calls", "after", "fixed", "all_fixed")}) + ",")
        print("}")
    if a.json:
        seen = None                                # 51 names once, not on every call
        for r in (r for m in res.values() for r in m["rows"] if r["tools"]):
            seen, r["tool_names"] = r["tool_names"], "as in the call above" if r["tool_names"] == seen else r["tool_names"]
        Path(a.json).write_text(json.dumps({"measured": time.strftime("%Y-%m-%d"), "times": len(next(iter(runs.values()))),
                                            "tokens_are": "characters / 4", "kinds": res}, indent=1, ensure_ascii=False) + "\n",
                                encoding="utf-8")
    for x in sorted(set(M.UNKNOWN)):
        print("The script had no answer for a call:", x)
    for x in bad:
        print("OVER " if "limit" in x else "FAIL ", x)
    print(f"{len(kinds)} kinds in {time.time() - t:.0f} s" + (", all inside their limits" if a.check and not bad else ""))
    return 1 if bad or M.UNKNOWN else 0


if __name__ == "__main__":
    sys.exit(main())
