"""Private support reports (ui/support_api.py): off without an address, a preview the user sees, the same payload sent,
keys hidden in the log lines."""
import json
from urllib.parse import urlparse

import pytest

from meshpool_harness import config as C
from meshpool_harness import policy as POL
from meshpool_harness.ui import support_api as SP

KEY = "sk-proj-abcdefghijklmnopqrstuvwxyz0123456789"


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "runs").mkdir(parents=True)
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    monkeypatch.delenv("MH_RUNS_DIR", raising=False)
    monkeypatch.delenv("MH_SUPPORT_ENDPOINT", raising=False)
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "none.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")              # the override is honoured only in tests
    POL.reload()
    lines = [f"line {i}" for i in range(300)]
    lines += [f"MESHPOOL_API_KEY={KEY}", "Authorization: Bearer abcdefghijklmnop123456",
              "GET /?k=SECRETLAUNCHKEY123 200", "password: hunter2hunter2"]
    (home / "runs" / "app.log").write_text("\n".join(lines) + "\n")
    yield tmp_path
    POL.reload()


def test_off_by_default_keeps_github(env):
    assert SP.endpoint() == ""
    assert SP.handle_post("/api/support/status", {}) == (200, {"enabled": False})
    assert SP.handle_post("/api/support/preview", {"note": "x"}) == (200, {"enabled": False})
    with pytest.raises(ValueError):
        SP.send("anything")
    assert ("MH_SUPPORT_ENDPOINT", "Private support address", "",) == tuple(
        next(f for f in C.FIELDS if f[0] == "MH_SUPPORT_ENDPOINT")[:3])


def test_plain_http_address_is_not_used(env, monkeypatch):
    monkeypatch.setenv("MH_SUPPORT_ENDPOINT", "http://support.example.com/r")
    assert SP.endpoint() == ""


def test_preview_is_redacted_and_send_sends_exactly_it(env, monkeypatch):
    monkeypatch.setenv("MH_SUPPORT_ENDPOINT", "https://support.example.com/r")
    st, pv = SP.handle_post("/api/support/preview", {"note": f"it broke, my key is {KEY}", "step": "Saving the deck"})
    assert st == 200 and pv["enabled"] and pv["host"] == "support.example.com"
    p = pv["payload"]
    assert set(p) == {"note", "version", "os", "step", "log", "incidents"}
    assert p["step"] == "Saving the deck" and "it broke" in p["note"]
    assert len(p["log"]) == 200 and p["log"][0] == "line 104"
    blob = json.dumps(p)
    for secret in (KEY, "abcdefghijklmnop123456", "SECRETLAUNCHKEY123", "hunter2hunter2"):
        assert secret not in blob
    sent = []

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b"{}"
    from meshpool_harness.core import http as H
    monkeypatch.setattr(H, "open", lambda req, timeout: (sent.append(req), R())[1])
    assert SP.handle_post("/api/support/send", {"id": pv["id"]}) == (200, {"ok": True})
    assert sent[0].full_url == "https://support.example.com/r" and sent[0].get_method() == "POST"
    assert json.loads(sent[0].data) == p                  # the exact payload the user saw
    with pytest.raises(ValueError):                       # one preview, one send
        SP.send(pv["id"])


def test_policy_address_wins(env, monkeypatch):
    monkeypatch.setenv("MH_SUPPORT_ENDPOINT", "https://user.example.com/r")
    (env / "none.json").write_text(json.dumps({"support_endpoint": "https://it.example.com/r"}))
    POL.reload()
    assert SP.endpoint() == "https://it.example.com/r"


def test_routes_go_through_the_token_checked_area():
    from meshpool_harness.ui import routes_extra as RX
    from meshpool_harness.ui import server as S
    assert "/api/support" in S.EXTRA_PREFIXES and ("/api/support", "support_api") in RX.AREAS
    assert RX.handle("POST", urlparse("/api/support/status"), b"{}")[0] == 200
    app = (C.APP / "meshpool_harness" / "ui" / "app.js").read_text(encoding="utf-8")
    # 0.0.47: "Report an issue" was removed from the app; the backend route stays for policy-managed installs.
    assert "/api/support/preview" not in app and "/api/support/send" not in app and "issues/new" not in app
