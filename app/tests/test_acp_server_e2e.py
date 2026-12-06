"""`meshpool acp` end to end: the real command in its own process, driven over stdio the way Zed, JetBrains AI Assistant
and T3 Code drive it, against a scripted OpenAI-compatible model on localhost. No network, no editor.

What an editor needs from the agent, each step checked on the wire:
  initialize -> session/new -> session/prompt (text chunks, a tool call, session/request_permission, the tool's
  result, stopReason end_turn) -> a denied edit leaves the file alone -> session/cancel ends a long turn with
  stopReason cancelled -> unknown sessions and unknown methods get JSON-RPC errors -> nothing but JSON on stdout.
The checks that need a real editor window are owner checks in OWNER_ACTIONS.md at the repository root."""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
MAKER = Path(__file__).resolve().parent / "fixtures" / "acp_write_hello.py"


# ------------------------------------------------------------------------------------------------ scripted model
class Model:
    """Answers chat completions from the conversation it is sent: a prompt that names a file gets a write_file call,
    the tool result gets a short reply, "slow" waits until the test lets it go. Calls that are not the agent's main
    turn (titles, summaries) get a plain short answer."""

    def __init__(self):
        self.bodies = []
        self.release = threading.Event()
        self.tool = None

    def answer(self, body):
        self.bodies.append(body)
        msgs = body.get("messages") or []
        last = msgs[-1] if msgs else {}
        user = next((m.get("content") for m in reversed(msgs) if m.get("role") == "user"), "") or ""
        if isinstance(user, list):
            user = " ".join(p.get("text", "") for p in user if isinstance(p, dict))
        has_tools = bool(body.get("tools"))
        if last.get("role") == "tool":
            out = str(last.get("content", ""))
            return {"content": "Wrote it." if "denied" not in out.lower() and "not allowed" not in out.lower()
                    else "Left it alone."}
        if has_tools and "WRITE hello.txt" in user:
            names = [t.get("function", {}).get("name") for t in body["tools"]]
            if "write_file" in names:                       # the Work agent and the lean core
                name, args = "write_file", {"path": "hello.txt", "content": "hi from acp\n"}
            elif "apply_patch" in names:
                name, args = "apply_patch", {"input": "*** Begin Patch\n*** Add File: hello.txt\n+hi from acp\n"
                                                      "*** End Patch"}
            else:                                           # the Code agent's default: Codex 0.171's one tool
                # Python writes the file, so the same command works in bash, sh and PowerShell (the Windows job)
                name, args = "exec_command", {"cmd": f"{Path(sys.executable).as_posix()} {MAKER.as_posix()}"}
            self.tool = name
            return {"content": "", "tool_calls": [{"id": "call_w1", "type": "function", "function": {
                "name": name, "arguments": json.dumps(args)}}]}
        if has_tools and "SLOW" in user:
            self.release.wait(20)
            return {"content": "finished slowly"}
        return {"content": "pong"}


@pytest.fixture
def model():
    m = Model()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"data": [{"id": "test-model"}]}).encode())

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            msg = m.answer(body)
            out = {"id": "x", "object": "chat.completion", "model": body.get("model", "test-model"),
                   "choices": [{"index": 0, "message": {"role": "assistant", **msg},
                                "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                   "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
    yield m
    m.release.set()
    srv.shutdown()


# ------------------------------------------------------------------------------------------------ editor side
class Editor:
    """A minimal ACP client: writes requests, reads every stdout line, answers permission requests by policy."""

    def __init__(self, proc, permit="allow_once"):
        self.p, self.permit = proc, permit
        self.q: "queue.Queue[dict]" = queue.Queue()
        self.updates, self.asked, self.junk = [], [], []
        self._id = 100
        self.replies: dict = {}
        self.cv = threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for raw in self.p.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self.junk.append(line)
                continue
            if msg.get("method") == "session/update":
                self.updates.append(msg["params"])
            elif msg.get("method") == "session/request_permission":
                self.asked.append(msg["params"])
                choice = self.permit
                res = {"outcome": {"outcome": "selected", "optionId": choice}} if choice else \
                    {"outcome": {"outcome": "cancelled"}}
                self.write({"jsonrpc": "2.0", "id": msg["id"], "result": res})
            elif "id" in msg and "method" not in msg:
                with self.cv:
                    self.replies[msg["id"]] = msg
                    self.cv.notify_all()

    def write(self, obj):
        self.p.stdin.write((json.dumps(obj) + "\n").encode())
        self.p.stdin.flush()

    def call(self, method, params=None, timeout=60, wait=True):
        self._id += 1
        rid = self._id
        self.write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        return self.wait(rid, timeout) if wait else rid

    def wait(self, rid, timeout=60):
        end = time.time() + timeout
        with self.cv:
            while rid not in self.replies:
                left = end - time.time()
                if left <= 0:
                    raise AssertionError(f"no reply to {rid} in {timeout}s; updates={self.updates[-5:]}")
                self.cv.wait(left)
            return self.replies[rid]

    def notify(self, method, params):
        self.write({"jsonrpc": "2.0", "method": method, "params": params})

    def text(self, sid):
        return "".join(u["update"]["content"].get("text", "") for u in self.updates
                       if u["sessionId"] == sid and u["update"].get("sessionUpdate") == "agent_message_chunk")


def _start(model, tmp_path, *args):
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MH_", "MESHPOOL_", "OPENAI_"))}
    env.update({
        "MESHPOOL_HOME": str(home), "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
        "MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_BASE_URL": model.url, "MH_MODEL": "test-model",
        "MH_STREAM": "0", "MH_SLOTS_DIR": str(tmp_path / "slots"), "MH_FAILURES_LOG": "off", "MH_RECOVER_MIN": "0",
        "MH_GRADER": "0", "MH_LEARN": "0", "MH_LOOK_REVIEW": "0", "MESHPOOL_SYSTEM_TRUST": "0",
        "MH_PRE_CI_REVIEW": "0", "MH_CRITIC": "0", "MH_NO_UPDATE_CHECK": "1",
        # "Ask before every command and change": where the OS sandbox exists (bubblewrap on the CI runners) ordinary
        # work in the folder otherwise runs without a question, and these tests are about the question
        "MH_SANDBOX_AUTO": "0",
        "PYTHONPATH": str(APP), "PYTHONIOENCODING": "utf-8",
    })
    proc = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "acp", *args], cwd=str(tmp_path),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    return proc


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "proj"
    p.mkdir()
    (p / "README.md").write_text("a project\n")
    return p


def _stop(proc):
    try:
        proc.stdin.close()
    except Exception:
        pass
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(5)


def _session(ed, project):
    init = ed.call("initialize", {"protocolVersion": 1, "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False}}}, timeout=60)
    assert "result" in init, init
    r = ed.call("session/new", {"cwd": str(project), "mcpServers": []}, timeout=120)
    assert "result" in r, r
    return init["result"], r["result"]["sessionId"]


# ------------------------------------------------------------------------------------------------ tests
def test_handshake_prompt_permission_and_tool_result(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc, permit="allow_once")
    try:
        init, sid = _session(ed, project)
        assert init["protocolVersion"] == 1
        assert init["agentInfo"]["name"] == "meshpool"
        assert init["agentCapabilities"]["loadSession"] is False
        assert init["authMethods"] == []

        r = ed.call("session/prompt", {"sessionId": sid, "prompt": [
            {"type": "text", "text": "Please WRITE hello.txt now"}]}, timeout=120)
        assert r.get("result", {}).get("stopReason") == "end_turn", (r, ed.updates[-5:])
        assert (project / "hello.txt").read_text() == "hi from acp\n"

        kinds = [u["update"]["sessionUpdate"] for u in ed.updates if u["sessionId"] == sid]
        assert "tool_call" in kinds and "tool_call_update" in kinds and "agent_message_chunk" in kinds
        call = next(u["update"] for u in ed.updates if u["update"].get("sessionUpdate") == "tool_call")
        assert call["status"] == "in_progress" and call["title"].startswith(model.tool)
        assert call["kind"] == ("execute" if model.tool == "exec_command" else "edit"), call
        done = next(u["update"] for u in ed.updates if u["update"].get("sessionUpdate") == "tool_call_update")
        assert done["toolCallId"] == call["toolCallId"] and done["status"] == "completed"
        assert len(ed.asked) == 1                                   # ask mode: the edit was put to the editor
        ask = ed.asked[0]
        assert ask["sessionId"] == sid
        assert {o["optionId"] for o in ask["options"]} == {"allow_once", "allow_always", "reject_once"}
        assert ask["toolCall"]["kind"] in ("edit", "execute")
        assert "Wrote it." in ed.text(sid)
        assert not ed.junk, ed.junk[:3]                              # stdout carried protocol only
    finally:
        _stop(proc)


def test_a_denied_edit_leaves_the_file_alone(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc, permit="reject_once")
    try:
        _, sid = _session(ed, project)
        r = ed.call("session/prompt", {"sessionId": sid, "prompt": [
            {"type": "text", "text": "WRITE hello.txt"}]}, timeout=120)
        assert r.get("result", {}).get("stopReason") == "end_turn", r
        assert not (project / "hello.txt").exists()
        assert len(ed.asked) == 1
        upd = [u["update"] for u in ed.updates if u["update"].get("sessionUpdate") == "tool_call_update"]
        assert upd and upd[-1]["status"] == "failed"
    finally:
        _stop(proc)


def test_auto_flag_runs_edits_without_asking(model, tmp_path, project):
    proc = _start(model, tmp_path, "--auto")
    ed = Editor(proc, permit=None)
    try:
        _, sid = _session(ed, project)
        r = ed.call("session/prompt", {"sessionId": sid, "prompt": [
            {"type": "text", "text": "WRITE hello.txt"}]}, timeout=120)
        assert r.get("result", {}).get("stopReason") == "end_turn", r
        assert (project / "hello.txt").exists() and not ed.asked
    finally:
        _stop(proc)


def test_cancel_ends_a_long_turn_as_cancelled(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc)
    try:
        _, sid = _session(ed, project)
        rid = ed.call("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": "SLOW job"}]},
                      wait=False)
        end = time.time() + 60                                       # wait until the model call is in flight
        while not any("SLOW" in json.dumps(b.get("messages", [])) for b in model.bodies) and time.time() < end:
            time.sleep(0.05)
        ed.notify("session/cancel", {"sessionId": sid})
        r = ed.wait(rid, timeout=60)
        model.release.set()
        assert r.get("result", {}).get("stopReason") == "cancelled", r
        # the session still works after a cancel
        r2 = ed.call("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": "ping"}]}, timeout=120)
        assert r2.get("result", {}).get("stopReason") == "end_turn", r2
    finally:
        model.release.set()
        _stop(proc)


def test_resource_blocks_reach_the_model(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc)
    try:
        _, sid = _session(ed, project)
        r = ed.call("session/prompt", {"sessionId": sid, "prompt": [
            {"type": "text", "text": "look at this"},
            {"type": "resource", "resource": {"uri": "file:///x/notes.md", "text": "EMBEDDED-MARKER"}},
            {"type": "resource_link", "uri": "file:///x/other.md", "name": "other.md"}]}, timeout=120)
        assert r.get("result", {}).get("stopReason") == "end_turn", r
        sent = json.dumps([b.get("messages") for b in model.bodies])
        assert "EMBEDDED-MARKER" in sent and "file:///x/notes.md" in sent and "file:///x/other.md" in sent
    finally:
        _stop(proc)


def test_errors_for_unknown_session_and_method(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc)
    try:
        _session(ed, project)
        r = ed.call("session/prompt", {"sessionId": "nope", "prompt": [{"type": "text", "text": "x"}]})
        assert r["error"]["code"] == -32602
        r = ed.call("session/load", {"sessionId": "nope"})
        assert r["error"]["code"] == -32601
        assert ed.call("authenticate", {"methodId": "x"}).get("result") == {}
        ed.p.stdin.write(b"not json\n[1,2]\n")                      # junk lines are skipped, not fatal
        ed.p.stdin.flush()
        assert "result" in ed.call("initialize", {"protocolVersion": 1})
    finally:
        _stop(proc)


def test_exits_cleanly_when_the_editor_closes_stdin(model, tmp_path, project):
    proc = _start(model, tmp_path)
    ed = Editor(proc)
    _session(ed, project)
    proc.stdin.close()
    assert proc.wait(20) == 0


def test_work_profile_session_and_edit(model, tmp_path, project):
    proc = _start(model, tmp_path, "--profile", "work")
    ed = Editor(proc, permit="allow_once")
    try:
        _, sid = _session(ed, project)
        r = ed.call("session/prompt", {"sessionId": sid, "prompt": [
            {"type": "text", "text": "WRITE hello.txt"}]}, timeout=180)
        assert r.get("result", {}).get("stopReason") == "end_turn", (r, ed.updates[-5:])
        assert (project / "hello.txt").read_text() == "hi from acp\n"
        assert not ed.junk, ed.junk[:3]
    finally:
        _stop(proc)
