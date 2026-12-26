"""0.0.44 Sign in with meshpool, end to end: MH_MESHPOOL_SIGNIN defaults to auto, which turns sign-in on wherever
meshpool's sign-in service accepts the desktop app (its discovery lists the scope and its authorize page takes the
client with a loopback redirect: staging today, production once meshpool registers the client there). When it is on,
signing in is the only way to connect a meshpool account; a revoked key asks the user to sign in again."""
from __future__ import annotations

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.core import errtext as ET
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as S
from tests.ui_rig import rig_fixture
from tests.test_meshpool_signin import CLIENT, KEY, _api, _browse, app_server, stub  # noqa: F401  (fixtures)

rig = rig_fixture("signin_errors")
UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


class Idp:
    """A sign-in service that only answers the availability check: discovery and the authorize page."""

    def __init__(self, scopes=("openid", MS.SCOPE), authorize_status=200, discovery=True, token_error="invalid_grant"):
        outer = self
        self.hits = 0

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits += 1
                u = urllib.parse.urlparse(self.path)
                if u.path == "/.well-known/openid-configuration" and discovery:
                    b = json.dumps({"scopes_supported": list(scopes)}).encode()
                    code = 200
                elif u.path == "/oauth/authorize":
                    q = dict(urllib.parse.parse_qsl(u.query))
                    ok = q.get("redirect_uri", "").startswith("http://127.0.0.1:") and q.get("scope") == MS.SCOPE
                    code, b = (authorize_status if ok else 400), b"<html>sign in</html>"
                else:
                    code, b = 404, b"{}"
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                outer.hits += 1
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code = 401 if token_error == "invalid_client" else 400
                b = json.dumps({"error": token_error}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def auto(home, monkeypatch):  # noqa: F811
    monkeypatch.setenv(MS.FLAG, "auto")                          # 0.0.46: on by default; auto is now asked for
    MS._PROBE.clear()
    made = []

    def make(**kw):
        idp = Idp(**kw)
        made.append(idp)
        monkeypatch.setenv(MS.URL_NAMES["authorize"], idp.url + "/oauth/authorize")
        monkeypatch.setenv(MS.URL_NAMES["token"], idp.url + "/oauth/token")
        monkeypatch.setenv(MS.CLIENT_NAME, "meshpool-desktop")
        return idp
    yield make
    MS._PROBE.clear()
    for i in made:
        i.close()


from tests.test_provider_setup import home  # noqa: E402,F401  (fixture)


def test_auto_turns_on_when_the_service_accepts_the_app(auto):
    assert MS.mode() == "auto"
    idp = auto()
    assert MS.enabled() and MS.available()
    assert S.get_settings()["meshpool_signin"] is True
    n = idp.hits
    assert MS.enabled() and idp.hits == n                       # cached: no second round trip
    MS._PROBE.clear()
    assert MS.available() and idp.hits == n                     # a restart reads the answer the last start wrote down
    assert json.loads(MS._probe_file().read_text())["ok"] is True


def test_a_service_without_the_scope_keeps_key_paste(auto):
    auto(scopes=("openid", "profile", "email"))                  # production today
    assert not MS.enabled() and "scope" in MS.probe_reason()
    assert S.get_settings()["meshpool_signin"] is False


def test_a_service_that_rejects_the_client_keeps_key_paste(auto):
    auto(authorize_status=400)                                   # production today: invalid client_id or redirect_uri
    assert not MS.enabled() and "client" in MS.probe_reason()


def test_no_answer_is_off_and_not_written_down(auto, monkeypatch):
    idp = auto()
    idp.close()
    assert not MS.enabled() and "did not answer" in MS.probe_reason()
    assert not MS._probe_file().exists()


def test_off_and_on_override_the_check(auto, monkeypatch):
    idp = auto()
    monkeypatch.setenv(MS.FLAG, "0")
    assert not MS.enabled() and idp.hits == 0                    # off never asks the service
    monkeypatch.setenv(MS.FLAG, "1")
    idp.close()
    assert MS.enabled()                                          # on does not depend on the check


def test_production_and_staging_defaults(home, monkeypatch):  # noqa: F811
    for k in (*MS.URL_NAMES.values(), MS.CLIENT_NAME):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv(MS.FLAG, "auto")
    seen = []
    monkeypatch.setattr(MS, "_ask_service", lambda a, c, t, tok="": seen.append((a, c)) or (True, ""))
    for gw, idp in (("https://llm.meshpool.ai/v1", "https://id.meshpool.ai"),
                    ("https://llm.stg.meshpool.ai/v1", "https://id.meshpool.ai")):   # 0.0.49: no staging sign-in
        MS._PROBE.clear()
        monkeypatch.setenv("MESHPOOL_BASE_URL", gw)
        assert MS.enabled()
        assert seen[-1] == (idp + "/oauth/authorize", "meshpool-desktop")
    MS._PROBE.clear()
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.openai.com/v1")   # another service's gateway: a meshpool
    assert MS.enabled() and seen[-1][0] == "https://id.meshpool.ai/oauth/authorize"   # account signs in to production
    MS._PROBE.clear()
    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1")
    n = len(seen)
    assert not MS.enabled() and len(seen) == n                   # a test gateway on this computer: no service


def test_auto_signs_in_end_to_end_through_the_app(stub, app_server, monkeypatch):  # noqa: F811
    """The flag unset (auto), the service accepts the app: setup's Sign in, the browser, the key saved."""
    monkeypatch.delenv(MS.FLAG, raising=False)
    MS._PROBE.clear()
    port, opened = app_server
    assert S.get_settings()["meshpool_signin"] is True
    st, r = _api(port, {"action": "start"})
    assert st == 200 and r["ok"]
    code, page = _browse(r["url"])
    assert code == 200 and "You are signed in" in page and KEY not in page
    assert _api(port, {"action": "status"})[1]["status"] == "done"
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    MS._PROBE.clear()


def test_an_authorize_page_that_answers_200_is_not_enough(auto):
    """Some services show an error page with 200: the token endpoint must know the client (invalid_grant for a made-up
    code), or sign-in stays off and nobody loses the key box."""
    auto(token_error="invalid_client")
    assert not MS.enabled() and "token endpoint" in MS.probe_reason()


def test_service_failures_are_told_apart_from_cancels():
    for m in (MS.NOT_SET_UP, MS.UNREACHABLE, MS.NO_KEY, "meshpool did not finish the sign-in (server_error). Try again.",
              "meshpool signed you in, but the key did not work: 401"):
        assert MS.service_failed(m), m
    for m in (MS.DENIED, MS.EXPIRED, MS.STALE, MS.NOT_INVITED):
        assert not MS.service_failed(m), m


def test_a_sign_in_that_fails_on_meshpools_side_asks_again_and_offers_no_key_box(stub, app_server, monkeypatch):  # noqa: F811
    port, _opened = app_server
    MS._PROBE.update(key="x", ok=True, t=0, ttl=1e12, why="")
    monkeypatch.setattr(MS, "begin", lambda redirect: (_ for _ in ()).throw(MS.SigninError(MS.UNREACHABLE)))
    st, r = _api(port, {"action": "start"})
    assert st == 200 and not r["ok"] and r["service_error"] is True
    assert not MS._PROBE                                         # the cached yes is forgotten: the next start asks again
    MS.LAST.update(status="error", message=MS.NOT_SET_UP)
    assert _api(port, {"action": "status"})[1]["service_error"] is True
    MS.LAST.update(status="error", message=MS.DENIED)
    assert "service_error" not in _api(port, {"action": "status"})[1]
    js, sj = (UI / "app.js").read_text(), (UI / "settings.js").read_text()
    assert "Use your meshpool API key instead" not in js         # 0.0.46: sign-in only, no key box to fall back to
    assert 'id="oMpKey"' not in js and 'id="mpKeyAlt' not in sj


# ---------------------------------------------------------------------------------------------- revoked key

def test_a_rejected_key_after_signing_in_asks_to_sign_in_again(monkeypatch):
    monkeypatch.setattr(MS, "enabled", lambda: True)
    assert ET.key_rejected("llm.meshpool.ai") == ET.SIGNIN_ENDED
    assert "Sign in again" in ET.SIGNIN_ENDED and "API key" not in ET.SIGNIN_ENDED
    assert ET.key_rejected("api.openai.com") == ET.KEY_REJECTED         # another service's key: change the key
    said = ET.explain('HTTP 401: {"error": {"message": "Invalid API key"}}', host="llm.meshpool.ai")
    assert ET.SIGNIN_ENDED in said and "no longer accepts this computer's meshpool sign-in" in said
    monkeypatch.setattr(MS, "enabled", lambda: False)
    assert ET.key_rejected("llm.meshpool.ai") == ET.KEY_REJECTED


def test_the_agent_turns_a_rejected_key_into_a_sign_in_again_event():
    src = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "agent" / "core.py").read_text()
    assert "_ETk.key_rejected(self._endpoint_host())" in src
    assert '"signin": True' in src


# ---------------------------------------------------------------------------------------------- the page

def test_setup_offers_only_sign_in_for_meshpool():
    js = (UI / "app.js").read_text()
    fn = js[js.index("function showOnboarding()"):js.index("/* Bring your context:")]
    assert "Use an API key instead" not in fn and 'id="oMpKey"' not in fn and 'id="oKey"' not in fn   # no key, ever
    assert "mpServerRow" not in js and "data-prov" not in fn            # 0.0.47: no server choice, no provider list
    assert 'id="oMpSign"' in fn and "mpSignIn(" in fn


def test_settings_has_sign_in_again_instead_of_a_key_box():
    js = (UI / "settings.js").read_text()
    assert 'id="mpSignIn"' in js and "signedIn ? 'signin.again' : 'signin.button'" in js
    page = js[js.index("async function providerPage"):js.index("async function stylesPage")]
    assert 'id="mpSave"' not in page and 'type="password"' not in page      # 0.0.47: always sign-in, never a key box


def test_a_chat_whose_sign_in_ended_has_a_sign_in_again_button(rig):
    """On the page: a press signs in, and the button says so. The browser's own page is the only part played here."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, "Say hello")
        asked, state = [], {"status": "pending"}

        def signin(route):
            act = json.loads(route.request.post_data)["action"]
            asked.append(act)
            route.fulfill(json={"ok": True, "url": "https://signin.test/"} if act == "start" else state)
        pg.route("**/api/signin", signin)
        pg.evaluate("t => applyEv({type: 'error', text: t, signin: true, again: true, i: 1e6})", ET.SIGNIN_ENDED)
        b = pg.locator("#col .note.bad").last.locator("[data-signin]")
        assert b.inner_text() == "Sign in again"
        b.click()
        pg.wait_for_selector("#col .note.bad .mpwait")                         # while the browser is open: open it again, copy the link, stop
        assert asked[0] == "start" and b.is_disabled()
        state["status"] = "done"
        pg.wait_for_function("() => document.querySelector('#col .note.bad [data-signin]').textContent === 'Signed in'")
        assert "status" in asked and pg.locator(".mpwait").count() == 0 and pg.errors == []
