"""Changing the meshpool key in Settings: paste it and press Save. One request (/api/onboard) checks the key and saves
it. A model, key scheme or address left by another provider never makes the right key read as refused, and none of
it stays after the save."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


@pytest.fixture
def gateway():
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send(404, {"detail": "Not Found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            seen.append((self.headers.get("Authorization"), body.get("model")))
            if self.headers.get("Authorization") != "Bearer sk-new-key-123456":
                return self._send(401, {"error": {"message": "Invalid proxy server token"}})
            if body.get("model") != "deepseek-v4.1-flash":       # meshpool does not serve the other provider's model
                return self._send(404, {"error": {"message": f"model {body.get('model')} does not exist"}})
            self._send(200, {"choices": [{"message": {"content": "pong"}}]})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()


def test_a_new_meshpool_key_saves_over_another_providers_model_and_scheme(home, gateway, monkeypatch):  # noqa: F811
    url, seen = gateway
    C.write({"MH_PROVIDER": "custom", "MESHPOOL_BASE_URL": "https://api.example.com/v1", "MH_MODEL": "gpt-4.1-mini",
             "MH_AUTH_SCHEME": "raw", "MH_AUTH_HEADER": "x-api-key", "MESHPOOL_API_KEY": "old-key-1234567"})
    monkeypatch.setenv("MH_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-new-key-123456"})
    assert r["ok"], r
    assert seen and seen[0] == ("Bearer sk-new-key-123456", "deepseek-v4.1-flash")   # the key, on meshpool's model
    saved = C.read()
    assert saved["MESHPOOL_API_KEY"] == "sk-new-key-123456" and saved["MH_PROVIDER"] == "meshpool"
    assert not saved.get("MH_MODEL") and not saved.get("MH_AUTH_SCHEME") and not saved.get("MH_AUTH_HEADER")


def test_a_wrong_key_is_not_saved(home, gateway, monkeypatch):  # noqa: F811
    url, _ = gateway
    C.write({"MH_PROVIDER": "meshpool", "MESHPOOL_API_KEY": "old-key-1234567"})
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-wrong-key-99999"})
    assert not r["ok"] and r["detail"] == "That key was not recognised. Check you copied all of it."
    assert C.read()["MESHPOOL_API_KEY"] == "old-key-1234567"


def test_settings_saves_the_meshpool_key_in_one_step():
    js = (UI / "settings2.js").read_text(encoding="utf-8")
    page = js[js.index("async function providerPage"):js.index("async function stylesPage")]
    assert 'id="mpSave"' in page and 'post("/api/onboard", {provider: "meshpool", key: k})' in page
    mp = page[page.index('<h4 class="sr-h first">meshpool API key</h4>'):page.index("Use another model service instead")]
    for step in ("pvTest", "pvScheme", "pvHeader", "pvModels"):    # no test button, key scheme or model pick for it
        assert step not in mp, step
    adv = page[page.index("Use another model service instead"):page.index("</details>`;")]
    assert 'id="pvScheme"' in adv and 'id="pvTest"' in adv          # those stay for another model service


def test_meshpool_login_changes_the_key_in_one_step(home, gateway, monkeypatch, capsys):  # noqa: F811
    """`meshpool login` with the key on standard input (no terminal): checked and saved, the old provider's model and
    scheme cleared; a wrong key is refused and the saved one kept."""
    import io

    from meshpool_harness import cli
    url, seen = gateway
    C.write({"MH_PROVIDER": "custom", "MESHPOOL_BASE_URL": "https://api.example.com/v1", "MH_MODEL": "gpt-4.1-mini",
             "MH_AUTH_SCHEME": "raw", "MESHPOOL_API_KEY": "old-key-1234567"})
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    monkeypatch.setattr("sys.stdin", io.StringIO("sk-wrong-key-99999\n"))
    assert cli.main(["login"]) == 1
    assert "not recognised" in capsys.readouterr().out and C.read()["MESHPOOL_API_KEY"] == "old-key-1234567"
    assert seen == [("Bearer sk-wrong-key-99999", "deepseek-v4.1-flash")]
    # each `meshpool login` is its own process; in one process the first loaded the saved settings into the environment,
    # replacing the stub's address with the saved custom one, and the second then asked the real meshpool
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    monkeypatch.setattr("sys.stdin", io.StringIO("sk-new-key-123456\n"))
    assert cli.main(["login"]) == 0
    assert seen[1:] == [("Bearer sk-new-key-123456", "deepseek-v4.1-flash")]         # checked by the stub, nowhere else
    assert "Saved. meshpool is connected." in capsys.readouterr().out
    saved = C.read()
    assert saved["MESHPOOL_API_KEY"] == "sk-new-key-123456" and saved["MH_PROVIDER"] == "meshpool"
    assert not saved.get("MH_MODEL") and not saved.get("MH_AUTH_SCHEME")


def test_settings_save_route_passes_each_field_to_its_own_setting(home, monkeypatch):  # noqa: F811
    """POST /api/provider/save sent its fields in the wrong order: the provider kind reached the key scheme, so Save
    always answered "The key scheme must be bearer, basic, token or raw" after a test that had connected."""
    import urllib.request
    from http.server import ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send(200, {"data": [{"id": "model-a"}, {"id": "model-b"}]})

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self._send(200, {"choices": [{"message": {"content": "pong"}}]})

    ep = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=ep.serve_forever, daemon=True).start()
    app = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=app.serve_forever, daemon=True).start()

    def post(route, body):
        req = urllib.request.Request(f"http://127.0.0.1:{app.server_address[1]}{route}", method="POST",
                                     data=json.dumps(body).encode(),
                                     headers={"X-Meshpool-Token": S.TOKEN, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    try:
        base = f"http://127.0.0.1:{ep.server_address[1]}/v1"
        form = {"base_url": base, "api_key": "sk-test-key-123456", "wire": "auto", "kind": "generic",
                "api_version": "", "auth_header": "", "auth_scheme": ""}
        assert post("/api/provider/test", form)["ok"]
        r = post("/api/provider/save", dict(form, default_model="model-b"))
        assert r.get("ok") and "error" not in r, r
        saved = C.read()
        assert saved["MH_MODEL"] == "model-b" and not saved.get("MH_AUTH_SCHEME") and not saved.get("MH_API_VERSION")
        r = post("/api/provider/save", dict(form, default_model="model-a", auth_scheme="token", auth_header="x-key"))
        assert r.get("ok"), r
        assert C.read()["MH_AUTH_SCHEME"] == "token" and C.read()["MH_AUTH_HEADER"] == "x-key"
    finally:
        app.shutdown()
        ep.shutdown()
