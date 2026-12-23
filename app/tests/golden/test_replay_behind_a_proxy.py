"""The golden flows run on a computer whose shell sets a proxy (a company network, the test kit's no_paid_calls.sh).

The replay model answers on a made-up name that resolves to this computer (conftest.REMOTE_NAME). With HTTP_PROXY set
and that name missing from NO_PROXY, each call went to the proxy instead: the chat waited out an outage that was not
there, and 23 golden tests failed one minute each with nothing wrong in the app."""
import pytest

from tests.golden.harness import run_flow
from tests.golden.replay import Say, write_file

PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


@pytest.mark.parametrize("no_proxy", [None, "127.0.0.1,localhost,::1"])
def test_the_replay_model_is_reached_when_the_shell_sets_a_proxy(proj, model, monkeypatch, no_proxy):
    for k in PROXIES:
        monkeypatch.setenv(k, "http://127.0.0.1:9")              # nothing listens there
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
        if no_proxy:
            monkeypatch.setenv(k, no_proxy)
    r = model(write_file("a.txt", "hi\n"), Say("Wrote a.txt."))
    out = run_flow(proj, r, "write a.txt", timeout=30)
    assert r.requests, "no call reached the replay model"
    assert out.state == "idle" and (proj / "a.txt").read_text().strip() == "hi"


def test_the_way_round_the_proxy_is_for_the_replay_name_only(model, monkeypatch):
    """The proxy is what keeps a test from a paid model (testkit/no_paid_calls.sh), so it stays for every other name."""
    import urllib.request
    for k in PROXIES:
        monkeypatch.setenv(k, "http://127.0.0.1:9")
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1,localhost,::1")
    model(Say("hi"))
    assert urllib.request.getproxies()["https"] == "http://127.0.0.1:9"
    for host in ("llm.meshpool.ai", "api.deepseek.com", "api.openai.com"):
        assert not urllib.request.proxy_bypass(host), host
