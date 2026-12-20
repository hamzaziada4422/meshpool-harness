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
from tests.test_meshpool_signin import CLIENT, KEY, _api, _browse, app_server, stub  # noqa: F401  (fixtures)

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


class Idp:
    """A sign-in service that only answers the availability check: discovery and the authorize page."""

    def __init__(self, scopes=("openid", MS.SCOPE), authorize_status=200, discovery=True):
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

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def auto(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv(MS.FLAG, raising=False)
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


def test_auto_is_the_default_and_turns_on_when_the_service_accepts_the_app(auto):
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
    for k in (*MS.URL_NAMES.values(), MS.CLIENT_NAME, MS.FLAG):
        monkeypatch.delenv(k, raising=False)
    seen = []
    monkeypatch.setattr(MS, "_ask_service", lambda a, c, t: seen.append((a, c)) or (True, ""))
    for gw, idp in (("https://llm.meshpool.ai/v1", "https://id.meshpool.ai"),
                    ("https://llm.stg.meshpool.ai/v1", "https://id.stg.meshpool.ai")):
        MS._PROBE.clear()
        monkeypatch.setenv("MESHPOOL_BASE_URL", gw)
        assert MS.enabled()
        assert seen[-1] == (idp + "/oauth/authorize", "meshpool-desktop")
    MS._PROBE.clear()
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.openai.com/v1")
    n = len(seen)
    assert not MS.enabled() and len(seen) == n                   # another gateway: no service, nothing asked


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
    fn = js[js.index("function onbSignin("):js.index("/* Bring your context:")]
    assert "Use an API key instead" not in fn and "oMpKey" not in fn
    assert "keyBox.hidden = mp" in fn                            # meshpool: no key box; another provider keeps its own
    assert "o._provPicked?.(id)" in js


def test_settings_has_sign_in_again_instead_of_a_key_box():
    js = (UI / "settings.js").read_text()
    assert 'id="mpSignIn"' in js and '"Sign in again"' in js
    i = js.index("const mpSign =")
    assert "S.settings?.meshpool_signin" in js[i:i + 200]


def test_a_chat_whose_sign_in_ended_has_a_sign_in_again_button():
    js = (UI / "app.js").read_text()
    assert 'data-signin="1"' in js and "mpSignIn(" in js and "async function mpSignedIn" in js
