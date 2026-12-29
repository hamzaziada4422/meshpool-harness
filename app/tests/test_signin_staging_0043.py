"""0.0.49: staging is removed; these tests now check that a staging gateway still signs in and saves on production.
Sign in with meshpool on staging (0.0.43): with only MH_MESHPOOL_SIGNIN=1 and the staging gateway set, the app signs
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


def test_even_the_staging_gateway_signs_in_at_production(staging):
    """0.0.49: sign-in is meshpool.ai only. Nothing falls back to id.stg.meshpool.ai, whatever gateway is set."""
    ep = MS.endpoints("authorize", "token")
    assert ep == {"client_id": "meshpool-desktop", "authorize": "https://id.meshpool.ai/oauth/authorize",
                  "token": "https://id.meshpool.ai/oauth/token"}
    url = MS.begin("http://127.0.0.1:8765/oauth/callback")
    assert url.startswith("https://id.meshpool.ai/oauth/authorize?") and "scope=meshpool.api_key" in url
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


def test_a_signed_in_key_is_checked_and_saved_on_production_with_a_model_it_serves(staging, monkeypatch):
    seen = []

    def check(vals, fresh=False):
        seen.append(dict(vals))
        if vals.get("MH_MODEL") == "meshpool-balanced":
            return {"ok": True, "wire": "openai"}
        return {"ok": False, "status": 404, "missing_model": True, "detail": "no such model"}
    monkeypatch.setattr(S, "_meshpool_key_list", lambda base, key: None)     # no free list here: the chat check decides
    monkeypatch.setattr(S, "test_connection", check)
    monkeypatch.setattr(S, "_listed", lambda base, key: ["other-model", "meshpool-balanced"])
    r = S.onboard({"provider": "meshpool", "key": "sk-mp-" + "a" * 40})
    assert r["ok"] and "llm.meshpool.ai" in r["base_url"]
    assert all("llm.meshpool.ai" in v["MESHPOOL_BASE_URL"] for v in seen)   # 0.0.49: never the staging gateway
    saved = C.read()
    assert STG not in str(saved.get("MESHPOOL_BASE_URL") or "") and saved["MH_MODEL"] == "meshpool-balanced"


def test_without_staging_the_key_still_goes_to_the_default_gateway(home, monkeypatch):  # noqa: F811
    monkeypatch.delenv("MESHPOOL_BASE_URL", raising=False)
    assert S.meshpool_gateway() == ""
    seen = []
    monkeypatch.setattr(S, "_meshpool_key_list", lambda base, key: None)     # no free list here: the chat check decides
    monkeypatch.setattr(S, "test_connection", lambda vals, fresh=False: seen.append(vals) or {"ok": True, "wire": "openai"})
    assert S.onboard({"provider": "meshpool", "key": "sk-mp-" + "b" * 40})["ok"]
    assert seen[0]["MESHPOOL_BASE_URL"].startswith("https://llm.meshpool.ai")
