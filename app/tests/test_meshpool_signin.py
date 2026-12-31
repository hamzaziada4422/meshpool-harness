"""Sign in with meshpool (core/meshpool_signin.py), end to end against a stub OAuth server on a loopback port.

The stub plays the sign-in service (authorize, token, device) and the gateway's chat endpoint, so the key the token
response carries goes through first-run setup's own save path (server.onboard): checked, then written owner-only."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import stat
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness import cli_app
from meshpool_harness import config as C
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

KEY = "sk-mp-signin-SECRETKEY-0123456789abcdef"
CLIENT = "meshpool-desktop-test"
OK = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Stub:
    """The sign-in service and the gateway in one loopback server."""

    def __init__(self):
        outer = self
        self.codes: dict = {}               # code -> (challenge, redirect_uri)
        self.deny = ""                      # an error code the authorize page answers with instead of a code
        self.device_script: list = []       # token answers for the device flow, in order
        self.seen: list = []                # (path, params) of every request

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _out(self, code, obj, headers=None):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                outer.seen.append((u.path, q))
                if u.path != "/authorize":
                    return self._out(404, {})
                assert q["code_challenge_method"] == "S256" and q["client_id"] == CLIENT
                assert q["scope"] == MS.SCOPE and q["response_type"] == "code"
                if outer.deny:
                    back = {"error": outer.deny, "state": q["state"]}
                else:
                    code = "code-" + os.urandom(6).hex()
                    outer.codes[code] = (q["code_challenge"], q["redirect_uri"])
                    back = {"code": code, "state": q["state"]}
                self.send_response(302)
                self.send_header("Location", q["redirect_uri"] + "?" + urllib.parse.urlencode(back))
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                u = urllib.parse.urlparse(self.path)
                if u.path == "/v1/chat/completions":            # the gateway's key check
                    outer.seen.append((u.path, {}))
                    if self.headers.get("Authorization") != "Bearer " + KEY:
                        return self._out(401, {"error": {"message": "bad key"}})
                    return self._out(200, OK)
                f = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                outer.seen.append((u.path, f))
                if u.path == "/device":
                    return self._out(200, {"device_code": "dev-123", "user_code": "WDJB-MJHT",
                                           "verification_uri": "https://meshpool.example/device",
                                           "expires_in": 600, "interval": 1})
                if u.path != "/token":
                    return self._out(404, {})
                if f.get("client_id") != CLIENT:
                    return self._out(401, {"error": "invalid_client"})
                if f.get("grant_type") == "authorization_code":
                    got = outer.codes.pop(f.get("code", ""), None)
                    if not got:
                        return self._out(400, {"error": "invalid_grant"})
                    chal = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()) \
                        .rstrip(b"=").decode()
                    if chal != got[0] or f.get("redirect_uri") != got[1]:
                        return self._out(400, {"error": "invalid_grant"})
                    return self._out(200, {"access_token": "at", "token_type": "Bearer",
                                           MS.KEY_FIELD: KEY, "email": "a@b.example"}, {"Cache-Control": "no-store"})
                if f.get("grant_type") == MS.DEVICE_GRANT:
                    nxt = outer.device_script.pop(0)
                    return self._out(200, {MS.KEY_FIELD: KEY}) if nxt == "ok" else self._out(400, {"error": nxt})
                return self._out(400, {"error": "unsupported_grant_type"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def stub(home, monkeypatch):  # noqa: F811
    s = Stub()
    monkeypatch.setenv("MH_MESHPOOL_SIGNIN", "1")
    monkeypatch.setenv("MH_SIGNIN_AUTHORIZE_URL", s.url + "/authorize")
    monkeypatch.setenv("MH_SIGNIN_TOKEN_URL", s.url + "/token")
    monkeypatch.setenv("MH_SIGNIN_DEVICE_URL", s.url + "/device")
    monkeypatch.setenv("MH_SIGNIN_CLIENT_ID", CLIENT)
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.url + "/v1")       # the gateway on this computer, as tests use it
    MS.cancel()
    C.write({"MH_MODEL": "deepseek-v4.1-flash"})                 # something saved before, to compare bytes with
    yield s
    MS.cancel()
    s.close()


@pytest.fixture
def app_server(monkeypatch):
    srv = S._Server(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(S, "HTTPD", [srv])
    opened: list = []
    monkeypatch.setattr(S, "_open_web", lambda url: opened.append(url) or False)
    yield srv.server_address[1], opened
    srv.shutdown()
    srv.server_close()


def _api(port, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/signin", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Meshpool-Token": S.TOKEN})
    try:
        with NOPROXY.open(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _browse(url):
    """The browser: open the authorize page and follow its redirect back to the app. Returns (status, page)."""
    try:
        with NOPROXY.open(url, timeout=20) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def _cfg() -> Path:
    return C.config_path()


def _owner_only(p: Path) -> bool:
    return sys.platform == "win32" or stat.S_IMODE(p.stat().st_mode) & 0o077 == 0


# ------------------------------------------------------------------------------------------------- browser (PKCE)

def test_pkce_through_the_app_server_saves_the_key_owner_only(stub, app_server):
    port, opened = app_server
    st, r = _api(port, {"action": "start"})
    assert st == 200 and r["ok"] and opened == [r["url"]]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r["url"]).query))
    assert q["redirect_uri"] == f"http://127.0.0.1:{port}/oauth/callback" and q["code_challenge_method"] == "S256"
    assert _api(port, {"action": "status"})[1]["status"] == "pending"
    code, page = _browse(r["url"])
    assert code == 200 and "You are signed in" in page and KEY not in page
    st, r = _api(port, {"action": "status"})
    assert r["status"] == "done" and KEY not in json.dumps(r)
    assert C.read()["MESHPOOL_API_KEY"] == KEY and _owner_only(_cfg())
    assert ("/v1/chat/completions", {}) in stub.seen                 # checked the way a pasted key is


def test_pkce_through_the_terminal_loopback_listener(stub, capsys):
    out: list = []
    rc = cli_app.login_signin([], open_browser=lambda url: _browse(url), say=out.append)
    assert rc == 0, out
    assert out[-1].startswith("Signed in.")
    redirect = next(q for p, q in stub.seen if p == "/authorize")["redirect_uri"]
    assert redirect.startswith("http://127.0.0.1:") and redirect.endswith("/oauth/callback")
    assert C.read()["MESHPOOL_API_KEY"] == KEY and _owner_only(_cfg())
    assert KEY not in "\n".join(out) + capsys.readouterr().out


def test_state_mismatch_is_refused(stub, app_server):
    port, _ = app_server
    before = _cfg().read_bytes()
    url = MS.begin("http://127.0.0.1:1/oauth/callback")
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))["state"]
    with pytest.raises(MS.SigninError, match="expired or was already used"):
        MS.finish(state[:-2] + "xx", "code-any")
    code, _page = _browse(f"http://127.0.0.1:{port}/oauth/callback?state=forged&code=x")
    assert code == 400
    assert MS.owns_state(state)                                       # the real sign-in is still waiting
    assert _cfg().read_bytes() == before


def test_denied_signin_leaves_settings_untouched(stub, app_server):
    port, _ = app_server
    before = _cfg().read_bytes()
    stub.deny = "access_denied"
    _st, r = _api(port, {"action": "start"})
    code, page = _browse(r["url"])
    assert code == 400 and "cancelled" in page
    assert _api(port, {"action": "status"})[1]["status"] == "error"
    assert _cfg().read_bytes() == before


def test_uninvited_user_gets_plain_words(stub, app_server):
    port, _ = app_server
    before = _cfg().read_bytes()
    stub.deny = "not_invited"
    _st, r = _api(port, {"action": "start"})
    _code, page = _browse(r["url"])
    assert "has not been invited" in page and "company admin" in page
    assert _cfg().read_bytes() == before


# ------------------------------------------------------------------------------------------------- device flow

def test_device_flow_pending_slow_down_success(stub):
    stub.device_script = ["authorization_pending", "slow_down", "ok"]
    slept: list = []
    out: list = []
    rc = cli_app.login_signin(["--device"], say=out.append, sleep=slept.append)
    assert rc == 0, out
    assert any("WDJB-MJHT" in x and "https://meshpool.example/device" in x for x in out)
    assert slept == [1, 1, 6]                                        # slow_down adds 5 seconds from then on
    assert C.read()["MESHPOOL_API_KEY"] == KEY and _owner_only(_cfg())


def test_device_flow_denied_leaves_settings_untouched(stub):
    before = _cfg().read_bytes()
    stub.device_script = ["authorization_pending", "access_denied"]
    out: list = []
    assert cli_app.login_signin(["--device"], say=out.append, sleep=lambda s: None) == 1
    assert out[-1] == MS.DENIED
    assert _cfg().read_bytes() == before


def test_device_flow_expired(stub):
    stub.device_script = ["expired_token"]
    out: list = []
    assert cli_app.login_signin(["--device"], say=out.append, sleep=lambda s: None) == 1
    assert "expired" in out[-1]


# ------------------------------------------------------------------------------------------------- flag off

def test_flag_off_refuses_everything(stub, app_server, monkeypatch):
    port, opened = app_server
    monkeypatch.setenv("MH_MESHPOOL_SIGNIN", "0")
    before = _cfg().read_bytes()
    st, r = _api(port, {"action": "start"})
    assert st == 403 and "not turned on" in r["error"] and not opened
    out: list = []
    assert cli_app.login_signin(["--device"], say=out.append) == 1 and "not turned on" in out[0]
    assert cli_app.login_signin([], say=out.append) is None          # plain `meshpool login` still asks for a key
    with pytest.raises(MS.SigninError):
        MS.begin("http://127.0.0.1:1/oauth/callback")
    assert S.get_settings()["meshpool_signin"] is False
    assert _cfg().read_bytes() == before


def test_https_required_except_loopback(stub, monkeypatch):
    monkeypatch.setenv("MH_SIGNIN_AUTHORIZE_URL", "http://meshpool.example/authorize")
    with pytest.raises(MS.SigninError, match="not set up"):
        MS.begin("http://127.0.0.1:1/oauth/callback")
    monkeypatch.setenv("MH_SIGNIN_AUTHORIZE_URL", "https://meshpool.example/authorize")
    assert MS.begin("http://127.0.0.1:1/oauth/callback").startswith("https://meshpool.example/authorize?")
    with pytest.raises(MS.SigninError):                              # the redirect must be a loopback address
        MS.begin("http://evil.example/oauth/callback")


def test_settings_rows_exist_and_default_on():
    f = {k: d for k, _l, d, _h in C.FIELDS}
    assert f["MH_MESHPOOL_SIGNIN"] == "1"              # 0.0.46: signing in is the only way to connect meshpool
    for k in ("MH_SIGNIN_AUTHORIZE_URL", "MH_SIGNIN_TOKEN_URL", "MH_SIGNIN_DEVICE_URL", "MH_SIGNIN_CLIENT_ID"):
        assert f[k] == ""


# ------------------------------------------------------------------------------------------------- the key stays out of logs

def test_key_never_in_logs(stub, app_server, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    port, _ = app_server
    _st, r = _api(port, {"action": "start"})
    _browse(r["url"])
    stub.device_script = ["authorization_pending", "ok"]
    assert cli_app.login_signin(["--device"], say=print, sleep=lambda s: None) == 0
    stub.codes.clear()
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert caplog.records and KEY not in caplog.text                 # something was logged, never the key
    cap = capsys.readouterr()
    assert KEY not in cap.out and KEY not in cap.err
    home_dir = Path(os.environ["MESHPOOL_HOME"])
    for p in home_dir.rglob("*"):
        if p.is_file() and p.resolve() != _cfg().resolve():
            assert KEY.encode() not in p.read_bytes(), p


def test_a_refused_key_never_appears_in_the_error(stub, monkeypatch):
    def bad_onboard(body, *_):
        return {"ok": False, "detail": f"Refused {body['key']} here."}
    monkeypatch.setattr(S, "onboard", bad_onboard)
    stub.device_script = ["ok"]
    with pytest.raises(MS.SigninError) as e:
        MS.device_wait(MS.device_start(), sleep=lambda s: None)
    assert KEY not in str(e.value) and "[key]" in str(e.value)


# ------------------------------------------------------------------------------------------------- review fixes

def test_loopback_wrong_state_does_not_end_the_real_login(stub):
    out: list = []

    def browser(url):
        redirect = next(iter(urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["redirect_uri"]))
        code, _ = _browse(redirect + "?state=forged&code=x")
        assert code == 400
        _browse(url)                                                  # the real sign-in still completes

    r = MS.browser_login(open_browser=browser, timeout=20, say=out.append)
    assert r.get("ok") and C.read()["MESHPOOL_API_KEY"] == KEY


def test_device_start_bad_numbers_are_refused(stub, monkeypatch):
    real = MS._post_form
    body = {"device_code": "d", "user_code": "u", "verification_uri": "https://meshpool.example/device",
            "interval": "soon", "expires_in": 600}
    monkeypatch.setattr(MS, "_post_form", lambda url, form: (200, dict(body)))
    with pytest.raises(MS.SigninError, match="not set up"):
        MS.device_start()
    body.update(interval=1)
    body["expires_in"] = "x"
    with pytest.raises(MS.SigninError, match="not set up"):
        MS.device_start()
    monkeypatch.setattr(MS, "_post_form", real)


def test_device_start_clamps_interval_and_lifetime(stub, monkeypatch):
    body = {"device_code": "d", "user_code": "u", "verification_uri": "https://meshpool.example/device",
            "interval": 9999, "expires_in": 999999}
    monkeypatch.setattr(MS, "_post_form", lambda url, form: (200, dict(body)))
    dev = MS.device_start()
    assert dev["interval"] == 60
    assert dev["expires_at"] - MS.time.time() <= 1800 + 1
    body["interval"] = -5
    assert MS.device_start()["interval"] == 1


def test_error_words_do_not_echo_odd_backend_text():
    msg = MS._error_words({"error": "<script>alert(1)</script> call 555"}, 502)
    assert "script" not in msg and "555" not in msg and "HTTP 502" in msg
    assert "oauth_thing" in MS._error_words({"error": "oauth_thing"}, 400)


def test_device_wait_rechecks_expiry_after_sleep(stub, monkeypatch):
    dev = {"device_code": "d", "interval": 1, "expires_at": MS.time.time() + 100}
    polled: list = []
    monkeypatch.setattr(MS, "device_poll", lambda d: polled.append(1) or {"status": "pending"})

    def sleeper(s):
        dev["expires_at"] = MS.time.time() - 1

    with pytest.raises(MS.SigninError, match="expired"):
        MS.device_wait(dev, sleep=sleeper)
    assert not polled
