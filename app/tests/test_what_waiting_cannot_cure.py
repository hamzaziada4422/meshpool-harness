"""A turn starts again by itself only when the service could not be reached. A model that goes silent ends the step once,
a certificate that is not trusted and a proxy that wants a sign-in end it at once, each with its real reason first. They
all read "Couldn't reach the model" or "did not answer", and the chat started the paid work again up to 20 times."""
import json
import socket
import ssl
import subprocess
import threading
import time

import pytest

from meshpool_harness.agent.core import Agent
from meshpool_harness.core import gateway as GW
from meshpool_harness.ui import agent_api as A
from test_connection_resume import _session

CERT = "HTTP 0: connection problem (<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate (_ssl.c:1028)>)"
TUNNEL = "HTTP 0: connection problem (<urlopen error Tunnel connection failed: 407 Proxy Authentication Required>)"
PLAIN_407 = "HTTP 407: <html><title>Sign in</title></html>"
NAME = "HTTP 0: connection problem (<urlopen error [Errno -2] Name or service not known>)"


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.example.invalid/v1")
    monkeypatch.delenv("MH_RECOVER_MIN", raising=False)
    GW.reset()
    said, sent = [], []
    a = Agent(str(tmp_path), mode="auto", emit=said.append)
    a.interactive = True
    a._sleep = lambda s: None

    def fails(raw, probe=None):
        def post(base, key, body, stream):
            sent.append(raw)
            raise RuntimeError(raw)
        a._post = post
        a._probe = lambda *x: probe or raw
        a.send("write the report")
        return next(e for e in reversed(said) if e["type"] == "error")
    yield a, fails, sent, said
    GW.reset()


def _resumes(err, monkeypatch, scheduled=None):
    monkeypatch.setattr(A, "RESUME_CONN_WAIT_S", 0.01)
    monkeypatch.setattr(A, "RESUME_WAIT_S", 0.01)
    s = _session()
    s.scheduled = scheduled
    s.auto_resume = True
    s.events += [{"type": "user", "text": "go"}, err, {"type": "turn_end"}]
    return s._resume_next(0) is not None


@pytest.mark.parametrize("raw,first", [
    (CERT, "Couldn't reach api.example.invalid (model deepseek-v4.1-flash): its security certificate could not be checked"),
    (TUNNEL, "The proxy between this computer and api.example.invalid (model deepseek-v4.1-flash) asked for a sign-in"),
    (PLAIN_407, "The proxy between this computer and api.example.invalid (model deepseek-v4.1-flash) asked for a sign-in")])
def test_a_certificate_or_a_proxy_sign_in_ends_at_once_with_its_reason(agent, monkeypatch, raw, first):
    a, fails, sent, said = agent
    probe = "tls: " + raw if raw is CERT else raw
    err = fails(raw, probe)
    assert err["text"].startswith(first), err["text"]
    assert err["again"] is True and err["resume"] is False, err
    assert len(sent) == (1 if raw is CERT else 4), len(sent)       # one 407 can be a hiccup: three short tries first
    assert not any(e.get("down") for e in said)                    # it did not wait for a service that is there
    assert not _resumes(err, monkeypatch) and not _resumes(err, monkeypatch, scheduled={"id": "t"})


def test_a_known_outage_that_turns_out_to_be_a_proxy_sign_in_ends_at_once(agent, monkeypatch):
    a, fails, sent, said = agent
    from meshpool_harness import providers as PV
    h = GW.health("https://api.example.invalid/v1", PV.endpoint("key")[1], PV.split(a.current_model())[1])
    h._mark_down()                                                 # another chat found it down
    err = fails(TUNNEL, TUNNEL)
    assert err["text"].startswith("The proxy between") and err["resume"] is False and not sent, err


def test_an_unknown_address_is_waited_for_and_named(agent, monkeypatch):
    a, fails, sent, said = agent
    monkeypatch.setenv("MH_RECOVER_INTERACTIVE_MIN", "0.01")
    err = fails(NAME, NAME)
    assert err["text"].startswith("Can't reach api.example.invalid: its name could not be found (DNS lookup failed)."), err["text"]
    assert "did not answer" not in err["text"] and err.get("resume") is not False
    assert _resumes(err, monkeypatch)
    waits = [e["text"] for e in said if e.get("down")]
    assert all("its name could not be found" in t for t in waits), waits


def test_a_silent_model_ends_the_step_once(agent, monkeypatch):
    """The clock runs for the test: each try is quiet for 120 s, as with the real limits (300 s in all)."""
    a, fails, sent, said = agent
    now = [time.time()]
    monkeypatch.setattr("meshpool_harness.agent.core.time.time", lambda: now[0])
    real = a._wait

    def wait(fn, *x, **k):
        try:
            return real(fn, *x, **k)
        except RuntimeError:
            now[0] += 120
            raise
    a._wait = wait
    err = fails("HTTP 0: connection problem (The read operation timed out)", "ok")
    assert err["text"].startswith("The model is not answering: nothing came back for 6 min."), err["text"]
    assert "Couldn't reach" not in err["text"] and err["again"] is True and err["resume"] is False
    assert len(sent) == 3, len(sent)
    assert not _resumes(err, monkeypatch) and err["silent"] is True


HANDSHAKE = ["[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1010)",
             "[SSL: SSLV3_ALERT_BAD_RECORD_MAC] sslv3 alert bad record mac (_ssl.c:2590)", "_ssl.c:989: The handshake operation timed out",
             "[SSL] record layer failure (_ssl.c:1010)"]


@pytest.mark.parametrize("why", HANDSHAKE)
def test_a_line_that_drops_in_the_handshake_is_a_lost_line(agent, monkeypatch, why):
    a, fails, sent, said = agent
    monkeypatch.setenv("MH_RECOVER_INTERACTIVE_MIN", "0.01")
    raw = f"HTTP 0: connection problem (<urlopen error {why}>)"
    err = fails(raw, raw)
    assert "certificate" not in err["text"] and err.get("resume") is not False, err
    assert _resumes(err, monkeypatch) and _resumes(err, monkeypatch, scheduled={"id": "t"})


@pytest.fixture
def tls(tmp_path):
    """A real HTTPS model server on this computer whose first two connections close in the handshake."""
    cert, key = str(tmp_path / "c.pem"), str(tmp_path / "k.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv = socket.create_server(("127.0.0.1", 0))
    seen = {"dropped": 0, "served": 0, "cert": cert, "url": f"https://localhost:{srv.getsockname()[1]}/v1"}

    def one(s):
        try:
            if seen["dropped"] < 2:
                seen["dropped"] += 1
                s.recv(2000)
                s.close()
                return
            t = ctx.wrap_socket(s, server_side=True)
            raw = b""
            while b"\r\n\r\n" not in raw:
                raw += t.recv(65536)
            head, _, rest = raw.partition(b"\r\n\r\n")
            size = next(int(x.split(b":")[1]) for x in head.split(b"\r\n") if x.lower().startswith(b"content-length")) \
                if b"content-length" in head.lower() else 0
            while len(rest) < size:
                rest += t.recv(65536)
            seen["served"] += 1
            out = json.dumps({"id": "x", "choices": [{"index": 0, "message": {"role": "assistant", "content": "RECOVERED"},
                              "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()
            t.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: "
                      + str(len(out)).encode() + b"\r\n\r\n" + out)
            t.close()
        except (OSError, ValueError):
            s.close()

    def loop():
        while True:
            try:
                s, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=one, args=(s,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    yield seen
    srv.close()


@pytest.mark.parametrize("trusted", [True, False])
def test_a_real_handshake_that_drops_recovers_and_an_untrusted_certificate_does_not(tls, tmp_path, monkeypatch, trusted):
    """Over a real TLS connection, with the real health check (conftest makes every check fail)."""
    from meshpool_harness.agent import core as K
    from meshpool_harness.core import http
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MESHPOOL_BASE_URL", tls["url"])
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.delenv("MH_RECOVER_MIN", raising=False)
    monkeypatch.setattr(GW, "BACKOFF_S", 0.2)
    monkeypatch.setattr(http, "_CTX", None)      # the trust is read once per process: another test may have loaded it
    monkeypatch.setattr(Agent, "_probe", lambda self, base, key, model: K._probe_once(base, key, model))
    if trusted:
        monkeypatch.setenv("SSL_CERT_FILE", tls["cert"])
    else:
        tls["dropped"] = 2                       # nothing drops: only the certificate is wrong
    said = []
    a = Agent(str(tmp_path), mode="auto", emit=said.append)
    a.interactive = True
    a.send("write a haiku")
    errors = [e for e in said if e["type"] == "error"]
    if trusted:
        assert tls["dropped"] == 2 and not errors
        assert any(e["type"] == "assistant" and "RECOVERED" in str(e.get("text")) for e in said)
    else:
        assert tls["served"] == 0 and errors[-1]["resume"] is False
        assert "security certificate could not be checked" in errors[-1]["text"]


@pytest.mark.parametrize("why", ["certificate verify failed: certificate has expired (_ssl.c:1000)", "Hostname mismatch, certificate is not valid for 'x'",
                                 "certificate verify failed: unable to get local issuer certificate"])
def test_a_certificate_that_fails_its_check_is_a_certificate(why):
    from meshpool_harness.core import nocure as NC
    assert NC.cause(f"HTTP 0: connection problem (<urlopen error {why}>)") == "cert"


def _works_after(agent, raws, jump=None):
    a, _, sent, said = agent

    def post(base, key, body, stream):
        sent.append(1)
        if len(sent) <= len(raws):
            if jump:
                jump()
            raise RuntimeError(raws[len(sent) - 1])
        return {"choices": [{"message": {"role": "assistant", "content": "Here it is."}, "finish_reason": "stop"}], "usage": {}}, False
    a._post, a._probe = post, lambda *x: "ok"
    return a.send("write")


@pytest.mark.parametrize("raw", [TUNNEL, PLAIN_407])
@pytest.mark.parametrize("times", [1, 3])
def test_a_proxy_that_hiccups_does_not_end_the_work(agent, raw, times):
    assert _works_after(agent, [raw] * times) == "Here it is."


def test_a_night_asleep_is_not_silence(agent, monkeypatch):
    now, real = [0.0], time.time
    monkeypatch.setattr("meshpool_harness.agent.core.time.time", lambda: real() + now[0])
    quiet = "HTTP 0: connection problem (The read operation timed out)"
    assert _works_after(agent, [quiet], jump=lambda: now.__setitem__(0, now[0] + 8 * 3600)) == "Here it is."


SILENT = {"type": "error", "text": "The model is not answering: nothing came back for 6 min.", "again": True, "resume": False, "silent": True}


def test_a_scheduled_run_tries_twice_more_after_a_silent_model_then_ends(monkeypatch):
    from meshpool_harness.core import nocure as NC
    assert NC.SILENT_WAITS_S == (300.0, 900.0)
    s = _session()
    s.scheduled, s.auto_resume, waited = {"id": "t"}, True, []
    s._pause = lambda wait, then, keep=None: waited.append(wait) or (then, [])

    def turn(*evs):
        n = len(s.events)
        s.events += [{"type": "user", "text": "go"}, *evs, {"type": "turn_end"}]
        return s._resume_next(n)
    assert [turn(SILENT) for _ in range(3)] == [(A.RESUME_NEXT, []), (A.RESUME_NEXT, []), None] and waited == [300.0, 900.0]
    assert turn(SILENT) and not turn({"type": "assistant", "text": "done"}) and turn(SILENT)      # a good turn: a new count
    assert waited[-2:] == [300.0, 300.0]


def test_a_scheduled_task_stays_claimed_during_the_long_wait(monkeypatch):
    from meshpool_harness import assistant as AS
    s, beats = _session(), []
    monkeypatch.setattr(AS, "renew", lambda *x: beats.append(x))
    s._lease, s._lease_beat = ("task", "token"), 0
    s._pause(0.6, "go")
    time.sleep(0.2)
    assert beats == [("task", "token")]


def _goal(monkeypatch):
    from meshpool_harness.agent import goal as GL
    s = _session()
    s.id, s.agent.budget_stopped, waited = "g", False, []
    st = {"goal": "g", "status": "working", "turns": 1, "budgets": {}, "rubric": [], "findings": {}}
    s.gs, s.goal, s._goal_turn, s._goal_idle, s._goal_net = st, "g", True, 0, 0
    monkeypatch.setattr(s, "_goal_ensure", lambda: st)
    monkeypatch.setattr(GL, "disk_changed", lambda *x: False)
    for name in ("_goal_save", "_goal_ping"):
        monkeypatch.setattr(s, name, lambda: None)
    monkeypatch.setattr(s, "_goal_hold", lambda on: None)
    monkeypatch.setattr(s, "_goal_spent", lambda: 0)
    return s, st, waited


@pytest.mark.parametrize("why", ["silent", "net"])
def test_stop_while_a_goal_waits_pauses_the_goal(monkeypatch, why):
    s, st, _ = _goal(monkeypatch)
    err = SILENT if why == "silent" else {"type": "error", "text": "Couldn't reach the model. (HTTP 0: timed out)"}
    s.events += [{"type": "user", "text": "go"}, err, {"type": "turn_end"}]
    threading.Timer(0.3, lambda: setattr(s, "_stop_req", True)).start()
    assert s._goal_next(0) is None
    assert st["status"] == "paused" and st["reason"] == "you stopped it" and "silent_n" not in st, st


def test_a_goal_tries_twice_more_then_pauses_with_the_reason(monkeypatch):
    s, st, waited = _goal(monkeypatch)
    s._pause = lambda wait, then, keep=None: waited.append(wait) or (then, [])

    def turn():
        n = len(s.events)
        s.events += [{"type": "user", "text": "go"}, SILENT, {"type": "turn_end"}]
        return s._goal_next(n)
    assert [turn() for _ in range(3)] == [(A.GOAL_NEXT, []), (A.GOAL_NEXT, []), None] and waited == [300.0, 900.0]
    assert st["status"] == "paused" and st["reason"] == "the model is not answering", st


def test_an_error_after_the_answer_does_not_take_the_answer_away(agent):
    a, fails, sent, said = agent
    a._chat = lambda turn: sent.append(1) or ({"content": "Half of it"}, False) if not sent else (_ for _ in ()).throw(RuntimeError(CERT))
    a.has_steers = lambda: len(sent) == 1                          # something was added: one more call, and that one fails
    assert a.send("write") == "Half of it"


def test_an_error_nobody_can_wait_out_is_no_outage_for_a_goal():
    out = A._turn_outcome([{"type": "user", "text": "go"}, {"type": "error", "resume": False, "text": "Couldn't reach the model"}])
    assert out["error"] and out["net"] is False


def test_a_lost_connection_still_resumes(monkeypatch):
    err = {"type": "error", "text": "Can't reach api.example.com. It did not answer for 3 min.", "again": True}
    assert _resumes(err, monkeypatch) and _resumes(err, monkeypatch, scheduled={"id": "t"})


def test_the_new_sentences_have_an_arabic_one():
    from test_arabic_main_path_0052 import _ar, _left
    said = ["The model is not answering: nothing came back for 6 min. Everything done so far is kept. Press Try again, or switch to another model.",
            "Can't reach api.example.invalid: its name could not be found (DNS lookup failed). meshpool tried for 3 min, then stopped waiting. Press Try again, or check the connection in Settings.",
            "The proxy between this computer and api.example.invalid (model m) asked for a sign-in (407 proxy authentication required). Put your proxy user name and password in HTTPS_PROXY (http://user:password@proxy:port), or ask your IT team which proxy to use."]
    for en, ar in zip(said, _ar(said, "err."), strict=True):
        assert ar and not _left([ar.replace("DNS", "").replace("HTTPS_PROXY", "")]), (en, ar)      # names stay as they are
