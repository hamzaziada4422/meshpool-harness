"""Sign-in error codes the service can send, shown in plain words.

The token endpoint and the browser redirect (?error=) both go through finish() or the device poll a person
starts. Unknown codes used to print the code itself, which trying again never fixes."""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from meshpool_harness import cli_app
from meshpool_harness.core import meshpool_signin as MS
from tests.test_meshpool_signin import KEY, _api, _browse, app_server, stub  # noqa: F401
from tests.test_provider_setup import home  # noqa: F401

NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Plain words a person should read. Invented backend text must never appear.
WORDS = {
    "no_seat": "This account has no seat in a workspace. Ask your workspace admin to add you.",
    "api_keys_disabled": "Your workspace does not allow keys for the app. Ask your workspace admin to turn them on.",
    "key_limit_reached": ("You have the most keys allowed. Delete one you no longer use on meshpool.ai under API keys, "
                          "then sign in again."),
    "workspace_not_ready": "Your workspace is still being set up. Try again in a few minutes.",
    "server_error": "meshpool had a problem on its side. Try again in a few minutes.",
}
BACKEND = "backend said do not show this"


class TokenErr:
    """A token endpoint that answers with one error code, plus a description the app must not show."""

    def __init__(self, error: str):
        outer = self
        self.error = error

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                body = json.dumps({"error": outer.error, "error_description": BACKEND}).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.seen: dict = {}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/token"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _code_from_authorize(url: str) -> tuple[str, str]:
    """Open the stub authorize page and read the code and state from the redirect, without calling the app."""
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        opener.open(url, timeout=20)
        raise AssertionError("authorize should redirect")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location") or ""
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(loc).query))
    return q["code"], q["state"]


@pytest.mark.parametrize("code", list(WORDS))
def test_token_endpoint_known_codes_are_plain_words(stub, monkeypatch, code):  # noqa: F811
    tok = TokenErr(code)
    monkeypatch.setenv("MH_SIGNIN_TOKEN_URL", tok.url)
    try:
        url = MS.begin("http://127.0.0.1:9/oauth/callback")
        auth_code, state = _code_from_authorize(url)
        with pytest.raises(MS.SigninError) as e:
            MS.finish(state, auth_code)
        said = str(e.value)
        assert said == WORDS[code]
        assert code not in said and BACKEND not in said and "did not finish" not in said
        assert KEY not in said
    finally:
        tok.close()


@pytest.mark.parametrize("code", list(WORDS))
def test_browser_redirect_known_codes_are_plain_words(stub, app_server, code):  # noqa: F811
    port, _ = app_server
    _st, r = _api(port, {"action": "start"})
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r["url"]).query))
    back = (f"http://127.0.0.1:{port}/oauth/callback?error={code}&state={q['state']}"
            f"&error_description={urllib.parse.quote(BACKEND)}")
    status, page = _browse(back)
    assert status == 400
    assert WORDS[code] in page
    assert BACKEND not in page and f"({code})" not in page
    assert _api(port, {"action": "status"})[1]["message"] == WORDS[code]


def test_device_poll_known_codes_are_plain_words(stub):  # noqa: F811
    stub.device_script = ["no_seat"]
    with pytest.raises(MS.SigninError) as e:
        MS.device_poll(MS.device_start())
    assert str(e.value) == WORDS["no_seat"]
    assert "no_seat" not in str(e.value)


def test_headless_terminal_not_set_up_says_how_to_use_a_key(home, monkeypatch):  # noqa: F811
    """A Linux terminal with no screen uses the device flow. Production has no device address, so sign-in is not
    set up; the person still needs a way in."""
    monkeypatch.setenv("MH_MESHPOOL_SIGNIN", "1")
    monkeypatch.delenv("MH_SIGNIN_DEVICE_URL", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    out: list = []
    assert cli_app.login_signin([], say=out.append) == 1
    assert "not set up on this computer" in out[0] and "--key" not in out[0]        # the app shows this one too: no command
    assert "meshpool login --key" in out[-1]
