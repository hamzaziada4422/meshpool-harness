"""Sign in with meshpool as a person does it: the app's own page in Chromium, the app's real check of the service, the
service's page in a second tab, the redirect back and the key check. The service is a stand-in on this computer that
answers as docs/dev/signin-contract.md says; it can refuse the app the way a service that is not set up does."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("playwright.sync_api")

from f1_support import sync_api  # noqa: E402
from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.core import meshpool_signin as MS  # noqa: E402
from meshpool_harness.ui import desktop as DT  # noqa: E402
from meshpool_harness.ui import server as S  # noqa: E402
from tests.test_provider_setup import home  # noqa: E402,F401  (fixture)

KEY = "sk-mp-flow-SECRETKEY-0123456789abcdef"


class Service:
    def __init__(self):
        me = self
        self.on, self.answer, self.codes = True, "", {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def out(self, code, body, kind="application/json", **head):
                b = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(code)
                for k, v in {"Content-Type": kind, "Content-Length": str(len(b)), **head}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                if u.path == "/.well-known/openid-configuration":
                    return self.out(200, {"scopes_supported": ["openid", "email"] + ([MS.SCOPE] if me.on else [])})
                if u.path == "/v1/models":
                    return self.out(200, {"data": [{"id": "deepseek-v4.1-flash"}]})
                if u.path != "/oauth/authorize":
                    return self.out(404, {})
                if not me.on or q.get("client_id") != "meshpool-desktop":
                    return self.out(400, "invalid client_id or redirect_uri", "text/plain")
                back = {"state": q["state"]}
                if me.answer:
                    back["error"] = me.answer
                else:
                    back["code"] = "c" + os.urandom(6).hex()
                    me.codes[back["code"]] = (q["code_challenge"], q["redirect_uri"])
                self.out(200, f"<a id=ok href='{q['redirect_uri']}?{urllib.parse.urlencode(back)}'>Continue</a>", "text/html")

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                if self.path.startswith("/v1/"):
                    good = self.headers.get("Authorization") == "Bearer " + KEY
                    return self.out(200 if good else 401, {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]} if good else {"error": {"message": "bad key"}})
                f = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
                if not me.on or f.get("client_id") != "meshpool-desktop":
                    return self.out(401, {"error": "invalid_client"})
                want = me.codes.pop(f.get("code", ""), None)
                got = base64.urlsafe_b64encode(hashlib.sha256(f.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
                if want != (got, f.get("redirect_uri")):
                    return self.out(400, {"error": "invalid_grant"})
                self.out(200, {"access_token": "at", "token_type": "Bearer", MS.KEY_FIELD: KEY}, **{"Cache-Control": "no-store"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def flow(home, monkeypatch):  # noqa: F811
    """(service, page, the addresses the app opened, times the app window was brought to the front)"""
    sv = Service()
    for n in (MS.FLAG, MS.CLIENT_NAME, *MS.URL_NAMES.values(), "MESHPOOL_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("MESHPOOL_BASE_URL", sv.url + "/v1")
    monkeypatch.setattr(MS, "ID_FOR_GATEWAY", {"127.0.0.1": sv.url, "llm.meshpool.ai": sv.url})
    MS._PROBE.clear()
    MS.cancel()
    opened, front = [], []
    monkeypatch.setattr(S, "_open_web", lambda url: opened.append(url) or False)
    monkeypatch.setattr(DT, "show_window", lambda: front.append(1) or True)
    srv = S._Server(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(S, "HTTPD", [srv])
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium here: {type(e).__name__}")
        ctx = b.new_context(viewport={"width": 1280, "height": 860})
        ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        p = ctx.new_page()
        p.errors = []
        p.on("pageerror", lambda e: p.errors.append(str(e)))
        p.goto(f"http://127.0.0.1:{srv.server_address[1]}/?t={S.TOKEN}")
        p.wait_for_function("() => typeof showOnboarding === 'function' && !document.querySelector('#app.booting')", timeout=30000)
        p.evaluate("() => showOnboarding()")
        p.wait_for_selector("#oMpSign")
        yield sv, p, opened, front
        assert p.errors == [], p.errors
        b.close()
    srv.shutdown()
    srv.server_close()
    sv.srv.shutdown()
    MS.cancel()
    MS._PROBE.clear()


def _wait(p, n, opened):
    for _ in range(100):
        if len(opened) >= n:
            return
        p.wait_for_timeout(100)
    raise AssertionError(f"the app opened {len(opened)} pages, not {n}: {p.inner_text('#oMpMsg')}")


def _continue(p, url):
    tab = p.context.new_page()
    tab.goto(url)
    tab.click("#ok")
    tab.wait_for_load_state()
    return tab


def test_first_run_signs_in_as_soon_as_the_service_is_switched_on(flow):
    sv, p, opened, front = flow
    sv.on = False
    p.click("#oMpSign")
    p.wait_for_selector("#oMpMsg.bad")
    assert "not switched on" in p.inner_text("#oMpMsg") or "does not accept this app" in p.inner_text("#oMpMsg")
    assert opened == [] and p.is_enabled("#oMpSign")                       # no error page is opened
    sv.on = True
    p.click("#oMpSign")
    _wait(p, 1, opened)
    tab = _continue(p, opened[0])
    assert "You are signed in" in tab.inner_text("body")
    p.wait_for_selector("#onbKey", state="hidden", timeout=20000)          # on to the next step by itself
    assert C.read()["MESHPOOL_API_KEY"] == KEY and KEY not in p.content() and front
    tab.reload()
    assert "You are signed in" in tab.inner_text("body")                   # a reload of that tab does not say it failed


def test_a_closed_sign_in_page_can_be_opened_again_or_given_up(flow):
    sv, p, opened, _ = flow
    p.click("#oMpSign")
    _wait(p, 1, opened)
    p.wait_for_selector(".mpwait")                                         # the first page was closed by mistake
    left, gap = p.evaluate("""() => { const r = s => document.querySelector(s).getBoundingClientRect();
        return [r('.mpwait button').left - r('#oMpMsg').left, r('.mpwait').top - r('#oMpMsg').bottom]; }""")
    assert abs(left) < 1 and gap >= 8, (left, gap)                         # in line with the text, with room above
    seen = "() => [...document.querySelectorAll('#oMpSignin button, #oMpSignin a')].filter(e => e.offsetParent).map(e => e.textContent)"
    assert p.evaluate(seen) == ["Open the page again", "Copy the link", "Cancel"]      # while it waits, nothing else to press
    p.click(".mpwait [data-w=copy]")
    assert p.evaluate("() => navigator.clipboard.readText()") == opened[0]
    p.click(".mpwait [data-w=stop]")
    p.wait_for_selector("#oMpSign:enabled", timeout=2000)
    assert p.query_selector(".mpwait") is None and p.inner_text("#oMpMsg") == ""
    assert p.evaluate("() => document.activeElement.id") == "oMpSign" and p.is_visible("#oCredit")     # back where it was
    p.click("#oMpSign")
    _wait(p, 2, opened)
    p.wait_for_selector(".mpwait")
    p.click(".mpwait [data-w=again]")
    _wait(p, 3, opened)
    _continue(p, opened[2])
    p.wait_for_selector("#onbKey", state="hidden", timeout=20000)
    assert C.read()["MESHPOOL_API_KEY"] == KEY


@pytest.mark.parametrize("answer,words", [("access_denied", "cancelled"), ("not_invited", "not been invited"),
                                          ("server_error", "a problem on its side")])
def test_a_refusal_is_said_in_plain_words_and_can_be_tried_again(flow, answer, words):
    sv, p, opened, front = flow
    sv.answer = answer
    p.click("#oMpSign")
    _wait(p, 1, opened)
    tab = _continue(p, opened[0])
    p.wait_for_selector("#oMpMsg.bad", timeout=10000)
    assert words in p.inner_text("#oMpMsg") and words in tab.inner_text("body")
    assert p.is_enabled("#oMpSign") and not C.read().get("MESHPOOL_API_KEY") and not front


def test_a_settings_file_that_cannot_be_written_ends_the_wait(flow, monkeypatch):
    sv, p, opened, _ = flow
    monkeypatch.setattr(MS, "_save", lambda tok: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    p.click("#oMpSign")
    _wait(p, 1, opened)
    _continue(p, opened[0])
    p.wait_for_selector("#oMpMsg.bad", timeout=10000)
    assert "did not finish the sign-in" in p.inner_text("#oMpMsg")


def test_signing_in_from_settings_waits_and_finishes_the_same_way(flow):
    sv, p, opened, _ = flow
    p.evaluate("() => { document.querySelector('#onb').remove(); openSettings('general'); }")
    p.click("#mpSignIn")
    _wait(p, 1, opened)
    p.wait_for_selector("#mpWait .mpwait")
    _continue(p, opened[0])
    p.wait_for_function("() => /^Signed in/.test(document.querySelector('.acct-t')?.innerText || '')", timeout=20000)
    assert C.read()["MESHPOOL_API_KEY"] == KEY and p.query_selector(".mpwait") is None
