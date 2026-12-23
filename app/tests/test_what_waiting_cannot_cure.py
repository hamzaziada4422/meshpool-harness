"""A turn starts again by itself only when the service could not be reached. A model that goes silent ends the step once,
a certificate that is not trusted and a proxy that wants a sign-in end it at once, each with its real reason first. They
all read "Couldn't reach the model" or "did not answer", and the chat started the paid work again up to 20 times."""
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
    assert err["again"] is True and err["resume"] is False and len(sent) == 1, (err, len(sent))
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
    assert not _resumes(err, monkeypatch) and not _resumes(err, monkeypatch, scheduled={"id": "t"})


def test_an_error_after_the_answer_does_not_take_the_answer_away(agent):
    a, fails, sent, said = agent
    a._chat = lambda turn: sent.append(1) or ({"content": "Half of it"}, False) if not sent else (_ for _ in ()).throw(RuntimeError(CERT))
    a.has_steers = lambda: len(sent) == 1                          # something was added: one more call, and that one fails
    assert a.send("write") == "Half of it"


def test_a_goal_pauses_too_and_does_not_pick_itself_up(agent):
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
