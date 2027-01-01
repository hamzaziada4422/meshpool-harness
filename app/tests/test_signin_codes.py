"""Sign-in refusals in the terminal and on the app's sign-in page."""
from __future__ import annotations

import sys
from urllib.parse import parse_qs, urlsplit

import pytest

from meshpool_harness import cli_app
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as SV

KEY = "zq7-Kd93mmAx81_tt04"
CASES = [
    ("no_seat", "This account has no seat in a workspace. Ask your workspace admin to add you.", "no_seat", False),
    ("api_keys_disabled", "Your workspace does not allow keys for the app. Ask your workspace admin to turn them on.", "keys_off", False),
    ("key_limit_reached", "You have the most keys allowed. Delete one you no longer use on meshpool.ai under API keys, "
     "then sign in again.", "key_limit", False),
    ("workspace_not_ready", "Your workspace is still being set up. Try again in a few minutes.", "workspace", True),
    ("server_error", "meshpool had a problem on its side. Try again in a few minutes.", "server_error", True),
]


@pytest.fixture
def signin(monkeypatch):
    monkeypatch.setenv(MS.FLAG, "1")
    monkeypatch.setenv(MS.CLIENT_NAME, "test-app")
    for name in MS.URL_NAMES:
        monkeypatch.setenv(MS.URL_NAMES[name], f"https://signin.example/{name}")
    monkeypatch.setattr(MS, "_FLOWS", {})
    monkeypatch.setattr(MS, "LAST", {"status": "idle", "message": ""})
    url = MS.begin("http://127.0.0.1:9/oauth/callback")
    return parse_qs(urlsplit(url).query)["state"][0]


@pytest.mark.parametrize("code,words,_,service_error", CASES, ids=[case[0] for case in CASES])
def test_token_refusal_has_plain_words(signin, monkeypatch, code, words, _, service_error):
    body = {"error": code, "error_description": f"Service detail with key {KEY}"}
    monkeypatch.setattr(MS, "_post_form", lambda url, form: (400, body))
    with pytest.raises(MS.SigninError) as exc:
        MS.finish(signin, "auth-code")
    assert KEY not in str(exc.value)
    assert str(exc.value) == words
    assert MS.service_failed(words) is service_error


@pytest.mark.parametrize("code,words,string_name,service_error", CASES, ids=[case[0] for case in CASES])
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_callback_refusal_uses_the_app_language(signin, monkeypatch, code, words, string_name, service_error, lang):
    monkeypatch.setattr(SV, "ui_lang", lambda: lang)
    with pytest.raises(MS.SigninError) as exc:
        MS.finish(signin, None, error=code)
    assert str(exc.value) == words
    string_key = "signin.srv_" + string_name
    assert SV._strings("en")[string_key] == words
    expected = SV._strings(lang)[string_key]
    assert expected in SV.signin_page(False, str(exc.value))
    status, reply = SV.signin_action({"action": "status"})
    assert status == 200 and reply["message"] == expected
    assert reply.get("service_error", False) is service_error


def test_device_poll_refusal_has_plain_words(signin, monkeypatch):
    monkeypatch.setattr(MS, "_post_form", lambda url, form: (400, {"error": "no_seat"}))
    with pytest.raises(MS.SigninError) as exc:
        MS.device_poll({"device_code": "device-code"})
    assert str(exc.value) == "This account has no seat in a workspace. Ask your workspace admin to add you."


def test_unknown_error_keeps_existing_words(signin):
    with pytest.raises(MS.SigninError) as exc:
        MS.finish(signin, None, error="other_error")
    assert str(exc.value) == "meshpool did not finish the sign-in (other_error). Try again."


def test_terminal_without_signin_shows_key_command(monkeypatch):
    monkeypatch.setenv(MS.FLAG, "1")
    monkeypatch.setattr(MS, "_setting", lambda name: "")
    monkeypatch.setattr(MS, "_gateway_host", lambda: "llm.meshpool.ai")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    out = []
    assert cli_app.login_signin([], say=out.append) == 1
    assert out == ["Sign in with meshpool is not set up on this computer. Ask your IT team.",
                   "You can also use an API key: meshpool login --key"]
