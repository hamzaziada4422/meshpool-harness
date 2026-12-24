"""Stop ends the request to the model, whatever moment it comes at, and an abandoned request says nothing more.

urllib takes the socket off the connection as soon as the headers are in, so Stop shut nothing after that: a model that
sent its headers and went silent kept its request, and its place in the queue, for minutes. Two such stops on a model on
this computer (two places) held every other chat. The server's side is what is looked at here."""
import json
import select
import shutil
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent


class _Server:
    """A model that does `script(n, handler)` and then keeps the line open; `closed[n]`: when the app hung up."""

    def __init__(self, script, tls=None):
        self.script, self.asked, self.closed = script, [], {}
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not body.get("messages"):
                    return self.send_error(404)
                n = len(me.asked)
                me.asked.append(body["messages"])
                try:
                    if me.script(n, self) == "done":
                        return
                    while True:
                        if select.select([self.connection], [], [], 0.05)[0] and not self.connection.recv(1):
                            break
                except OSError:
                    pass
                me.closed[n] = time.time()

            def headers_out(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.flush()

            def say(self, text):
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': text}}]})}\n\n".encode())
                self.wfile.flush()

            def end(self):
                self.wfile.write(b'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')
                return "done"
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        if tls:
            cx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            cx.load_cert_chain(*tls)
            self.srv.socket = cx.wrap_socket(self.srv.socket, server_side=True)
        self.url = f"http{'s' if tls else ''}://localhost:{self.srv.server_address[1]}/v1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def serve(tmp_path, monkeypatch):
    made = []

    def start(script, https=False):
        tls = None
        if https:
            if not shutil.which("openssl"):
                pytest.skip("openssl is not installed")
            tls = (str(tmp_path / "c.pem"), str(tmp_path / "k.pem"))
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost", "-addext",
                            "subjectAltName=DNS:localhost", "-days", "1", "-keyout", tls[1], "-out", tls[0]], check=True, capture_output=True)
            monkeypatch.setattr(core._mhttp, "tls_context", lambda: ssl.create_default_context(cafile=tls[0]))
        s = _Server(script, tls)
        made.append(s)
        monkeypatch.setenv("MESHPOOL_BASE_URL", s.url)
        monkeypatch.setenv("MESHPOOL_API_KEY", "k")
        return s
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Agent, "_probe", lambda self, *a: "ok")     # the service is up: only this reply was dropped
    core.GW.reset()
    yield start
    for s in made:
        s.srv.shutdown()
    core.GW.reset()


def _until(fn, secs=10):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def _send(a, text):
    t = threading.Thread(target=lambda: a.send(text), daemon=True)
    t.start()
    return t


def _headers_then_words(n, h):
    h.headers_out()
    h.say("Let me think. ")


SILENT = {"before the headers": lambda n, h: None, "after the headers": lambda n, h: h.headers_out(),
          "after some words": _headers_then_words}


@pytest.mark.parametrize("https", [False, True])
@pytest.mark.parametrize("when", list(SILENT))
def test_stop_ends_the_request_and_gives_its_place_back_at_once(tmp_path, serve, when, https):
    srv = serve(SILENT[when], https)
    a = Agent(str(tmp_path), mode="auto")
    t = _send(a, "hi")
    assert _until(lambda: srv.asked)
    time.sleep(0.5)                                            # the words and the headers are in, silence since
    gate = core.GW.health(srv.url, "k", a.current_model()).gate
    assert gate.inflight == 1
    t0 = time.time()
    a.stop()
    t.join(5)
    assert not t.is_alive() and gate.inflight == 0, gate.inflight
    assert _until(lambda: 0 in srv.closed, 3) and srv.closed[0] - t0 < 1.5, srv.closed
    time.sleep(0.3)
    assert gate.inflight == 0                                  # given back once, not twice


def test_two_stopped_chats_do_not_hold_the_next_one(tmp_path, serve):
    srv = serve(lambda n, h: _headers_then_words(n, h) if n < 2 else (h.headers_out(), h.say("Hello."), h.end())[-1])
    for i in range(2):                                         # a model on this computer takes two calls at once
        a = Agent(str(tmp_path), mode="auto")
        t = _send(a, "hi")
        assert _until(lambda: len(srv.asked) == i + 1)
        time.sleep(0.4)
        a.stop()
        t.join(5)
    t0 = time.time()
    assert Agent(str(tmp_path), mode="auto").send("hi") == "Hello." and time.time() - t0 < 8


# ---------- what an earlier try or an abandoned request said is not the answer -------------------------------------------

OLD = "First I will read all the files in the folder and after that I will write the summary you asked for. "


def _dropped_once(n, h):
    """The first try drops after OLD, the second one works and calls a tool."""
    h.headers_out()
    if n == 0:
        h.say(OLD)
        return "done"                                          # the line closes with no end: a dropped reply
    call = {"index": 0, "id": "c1", "type": "function", "function": {"name": "bash", "arguments": '{"command": "echo hi"}'}}
    h.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': 'Reading.', 'tool_calls': [call]}}]})}\n\n".encode())
    return h.end()


def _replies(a):
    return [m["content"] for m in a.messages if m["role"] == "assistant"]


def test_after_stop_the_history_has_what_was_being_said_not_an_earlier_try(tmp_path, serve, monkeypatch):
    def script(n, h):
        if n < 2:
            return _dropped_once(n, h)
        h.headers_out()
        h.say("Revenue is 42 million. ")
    srv = serve(script)
    a = Agent(str(tmp_path), mode="bypass")
    t = _send(a, "summarise")
    assert _until(lambda: len(srv.asked) == 3, 20)
    time.sleep(0.5)
    a.stop()
    t.join(5)
    assert _replies(a)[0] == "Reading." and _replies(a)[-1].startswith("Revenue is 42 million."), _replies(a)
    assert not any("First I will" in x for x in _replies(a))


def test_a_turn_that_fails_later_does_not_show_an_earlier_try_as_its_reply(tmp_path, serve, monkeypatch):
    srv = serve(_dropped_once)
    said = []
    a = Agent(str(tmp_path), mode="bypass", emit=said.append)
    real = a._chat

    def chat(turn):
        if len(srv.asked) >= 2:
            raise RuntimeError("HTTP 500: internal")
        return real(turn)
    a._chat = chat
    a.send("summarise")
    assert not any("First I will" in str(e.get("text")) and e["type"] == "assistant" for e in said)
    assert not any("First I will" in x for x in _replies(a)), _replies(a)


@pytest.mark.parametrize("late", ["words", "drop"])
def test_an_abandoned_request_says_nothing_in_the_next_turn(tmp_path, serve, monkeypatch, late):
    """The socket cannot always be shut in time (words already on their way): the old request then ends in the next turn."""
    go = threading.Event()

    def script(n, h):
        h.headers_out()
        if n == 0:
            h.say(OLD)
            go.wait(10)
            if late == "words":
                h.say("LATE WORDS ")
                return h.end()
            return "done"
        h.say("Paris. ")
    srv = serve(script)
    said = []
    a = Agent(str(tmp_path), mode="auto", emit=said.append)
    monkeypatch.setattr(a, "_abort_live", lambda: None)        # a line that Stop could not close
    t = _send(a, "lakes?")
    assert _until(lambda: any(e["type"] == "text_delta" for e in said))
    a.stop()
    t.join(5)
    t = _send(a, "the capital of France?")
    assert _until(lambda: any("Paris" in str(e.get("text")) for e in said))
    n = len(said)
    go.set()
    time.sleep(1)
    assert not [e for e in said[n:] if e["type"] in ("stream_reset", "text_delta", "thought", "status")], said[n:]
    a.stop()
    t.join(5)
    assert _replies(a)[-1].startswith("Paris."), _replies(a)
    assert _replies(a)[0].startswith("First I will")
