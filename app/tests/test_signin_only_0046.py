"""0.0.46 Sign in with meshpool is the only way to connect a meshpool account: MH_MESHPOOL_SIGNIN unset is on (no key
box, no key fallback after a failure), a Production / Staging (testing) choice points sign-in at staging while
production's sign-in service does not accept the app yet, and a production sign-in that cannot work says so plainly
instead of opening an error page."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

pytestmark = pytest.mark.fast
UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
PROD, STG = MS.SERVERS["production"], MS.SERVERS["staging"]


@pytest.fixture
def mp(home, monkeypatch):  # noqa: F811
    for k in (*MS.URL_NAMES.values(), MS.CLIENT_NAME, MS.FLAG, "MESHPOOL_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    MS._PROBE.clear()
    asked = []
    monkeypatch.setattr(MS, "_ask_service", lambda a, c, t, tok="": asked.append(a) or (False, "the service does not offer the meshpool.api_key scope"))
    yield asked
    MS._PROBE.clear()


def _probe(ok: bool, why: str = ""):
    key = (MS._default(MS.URL_NAMES["authorize"]) + "|" + MS._default(MS.CLIENT_NAME))
    MS._PROBE.update(key=key, ok=ok, t=time.time(), ttl=1e9, why=why)


def test_unset_is_on_without_asking_the_service(mp):
    assert MS.mode() == "on" and MS.enabled() and mp == []
    assert S.get_settings()["meshpool_signin"] is True


@pytest.mark.parametrize("v,want", [("auto", "auto"), ("0", "off"), ("off", "off"), ("1", "on"), ("on", "on"), ("", "on")])
def test_the_flag_still_overrides(mp, monkeypatch, v, want):
    monkeypatch.setenv(MS.FLAG, v)
    assert MS.mode() == want


def test_the_server_choice_writes_the_gateway(mp):
    assert MS.server() == "production"                                   # meshpool's default gateway
    assert MS.set_server("staging") == "staging"
    assert C.read()["MESHPOOL_BASE_URL"] == STG and MS.server() == "staging"
    assert MS.endpoints("authorize")["authorize"] == "https://id.stg.meshpool.ai/oauth/authorize"
    assert MS.set_server("production") == "production" and C.read()["MESHPOOL_BASE_URL"] == PROD
    with pytest.raises(MS.SigninError):
        MS.set_server("https://evil.example/v1")                         # only the two named servers
    assert C.read()["MESHPOOL_BASE_URL"] == PROD


def test_the_choice_shows_while_production_is_not_ready_and_on_staging(mp, monkeypatch):
    _probe(False, "the service does not offer the meshpool.api_key scope")
    assert MS.server_choice()                                            # production today: a way to test
    _probe(True)
    assert not MS.server_choice()                                        # production works: no choice to make
    monkeypatch.setenv("MESHPOOL_BASE_URL", STG)
    assert MS.server_choice()                                            # on staging: always a way back
    monkeypatch.setenv(MS.FLAG, "0")
    assert not MS.server_choice()                                        # sign-in off: key box, no choice
    monkeypatch.setenv(MS.FLAG, "1")
    monkeypatch.setenv(MS.URL_NAMES["authorize"], "https://id.example.com/authorize")
    assert not MS.server_choice()                                        # a service set by hand: not meshpool's


def test_the_choice_never_waits_on_the_network(mp, monkeypatch):
    started = []
    monkeypatch.setattr(MS.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: started.append(kw["name"])})())
    assert MS.server_choice() and started == ["signin-probe"] and mp == []   # asked in the background


def test_a_production_sign_in_that_cannot_work_says_so_and_opens_nothing(mp, monkeypatch):
    _probe(False, "the service does not offer the meshpool.api_key scope")
    opened = []
    monkeypatch.setattr(MS, "begin", lambda redirect: opened.append(redirect) or "https://id.meshpool.ai/oauth/authorize")
    st, r = S.signin_action({"action": "start"})
    assert st == 200 and not r["ok"] and r["service_error"] is True and not opened
    assert r["detail"] == MS.NOT_READY_PROD and "Staging (testing)" in r["detail"] and "API key" not in r["detail"]
    assert not MS._PROBE                                                 # asked again on the next try


def test_no_answer_reads_as_offline_not_as_not_set_up(mp):
    _probe(False, "the sign-in service did not answer")
    assert MS.not_ready() == MS.UNREACHABLE


def test_staging_that_is_not_ready_does_not_point_at_staging(mp, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", STG)
    _probe(False, "the token endpoint does not accept the meshpool-desktop client (invalid_client)")
    assert MS.not_ready() == MS.NOT_READY and "Staging" not in MS.NOT_READY


def test_addresses_set_by_hand_are_not_checked_before_the_browser(mp, monkeypatch):
    monkeypatch.setenv(MS.URL_NAMES["authorize"], "https://id.example.com/authorize")
    MS.check_ready()                                                     # no raise, no probe
    assert mp == []


def test_the_app_server_switches_server_and_settings_say_which(mp):
    st, r = S.signin_action({"action": "server", "server": "staging"})
    assert st == 200 and r == {"ok": True, "server": "staging"}
    s = S.get_settings()
    assert s["meshpool_server"] == "staging" and s["meshpool_server_choice"] is True
    st, r = S.signin_action({"action": "server", "server": "nope"})
    assert st == 200 and not r["ok"]


def test_no_message_points_at_a_key_while_sign_in_is_on():
    for m in (MS.NOT_SET_UP, MS.NOT_READY, MS.NOT_READY_PROD, MS.UNREACHABLE, MS.NO_KEY):
        assert "API key" not in m, m
        assert MS.service_failed(m), m


def test_the_page_has_no_key_fallback_and_has_the_server_choice():
    js, sj, css = (UI / "app.js").read_text(), (UI / "settings.js").read_text(), (UI / "app.css").read_text()
    assert "Use your meshpool API key instead" not in js + sj
    assert 'id="oMpKey"' not in js and 'id="mpKeyAlt' not in sj
    assert "function mpServerRow(" in js and "meshpool_server_choice" in js
    assert '"Staging (testing)"' in js and 'action: "server"' in js
    assert 'mpServerRow($("#mpSignIn", b)' in sj                          # Settings, meshpool account
    assert ".mpserver{" in css and ".mpsv.on{" in css
