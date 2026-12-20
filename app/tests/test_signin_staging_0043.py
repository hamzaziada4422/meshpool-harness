"""Sign in with meshpool on staging (0.0.43): with only MH_MESHPOOL_SIGNIN=1 and the staging gateway set, the app signs
in at meshpool's staging sign-in service, and the key it gets is checked and saved against the staging gateway with a
model staging serves (checked live on staging, Dec 2026: before this, the key was checked against production)."""
from __future__ import annotations

import pytest

from meshpool_harness import config as C
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

pytestmark = pytest.mark.fast
STG = "https://llm.stg.meshpool.ai/v1"


@pytest.fixture
def staging(home, monkeypatch):  # noqa: F811
    monkeypatch.setenv(MS.FLAG, "1")
    monkeypatch.setenv("MESHPOOL_BASE_URL", STG)
    for k in (*MS.URL_NAMES.values(), MS.CLIENT_NAME):
        monkeypatch.delenv(k, raising=False)
    return home


def test_the_staging_gateway_signs_in_at_the_staging_sign_in_service(staging):
    ep = MS.endpoints("authorize", "token")
    assert ep == {"client_id": "meshpool-desktop", "authorize": "https://id.stg.meshpool.ai/oauth/authorize",
                  "token": "https://id.stg.meshpool.ai/oauth/token"}
    url = MS.begin("http://127.0.0.1:8765/oauth/callback")
    assert url.startswith("https://id.stg.meshpool.ai/oauth/authorize?") and "scope=meshpool.api_key" in url
    with pytest.raises(MS.SigninError):
        MS.endpoints("device")                   # the service has no device flow yet: not set up, never a guess


def test_settings_still_win_and_a_test_gateway_has_no_default(staging, monkeypatch):
    monkeypatch.setenv(MS.CLIENT_NAME, "other-client")
    monkeypatch.setenv(MS.URL_NAMES["token"], "https://id.example.com/token")
    ep = MS.endpoints("authorize", "token")
    assert ep["client_id"] == "other-client" and ep["token"] == "https://id.example.com/token"
    monkeypatch.delenv(MS.CLIENT_NAME)
    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1")      # a gateway on this computer: no service
    with pytest.raises(MS.SigninError):
        MS.endpoints("authorize", "token")
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.openai.com/v1")  # another service's: meshpool accounts sign
    monkeypatch.delenv(MS.URL_NAMES["token"])                                # in to production (0.0.46)
    assert MS.endpoints("authorize", "token")["authorize"] == "https://id.meshpool.ai/oauth/authorize"


def test_a_staging_key_is_checked_and_saved_on_staging_with_a_model_it_serves(staging, monkeypatch):
    seen = []

    def check(vals, fresh=False):
        seen.append(dict(vals))
        if vals.get("MH_MODEL") == "meshpool-balanced":
            return {"ok": True, "wire": "openai"}
        return {"ok": False, "status": 404, "missing_model": True, "detail": "no such model"}
    monkeypatch.setattr(S, "test_connection", check)
    monkeypatch.setattr(S, "_served_default", lambda base, key: "meshpool-balanced")
    r = S.onboard({"provider": "meshpool", "key": "sk-mp-" + "a" * 40})
    assert r["ok"] and r["base_url"] == STG
    assert {v["MESHPOOL_BASE_URL"] for v in seen} == {STG}           # never the production gateway
    saved = C.read()
    assert saved["MESHPOOL_BASE_URL"] == STG and saved["MH_MODEL"] == "meshpool-balanced"


def test_without_staging_the_key_still_goes_to_the_default_gateway(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("MESHPOOL_BASE_URL", raising=False)
    assert S.meshpool_gateway() == ""
    seen = []
    monkeypatch.setattr(S, "test_connection", lambda vals, fresh=False: seen.append(vals) or {"ok": True, "wire": "openai"})
    assert S.onboard({"provider": "meshpool", "key": "sk-mp-" + "b" * 40})["ok"]
    assert seen[0]["MESHPOOL_BASE_URL"].startswith("https://llm.meshpool.ai")
