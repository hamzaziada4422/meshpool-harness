"""The bot-check page loader (meshpool_harness/sharp_fetch.py, adapted from sharp-search) and how web.fetch uses it
behind MH_SHARP_FETCH. Everything runs against a local server on port 0: no internet."""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import sharp_fetch as SF, web as W  # noqa: E402


ARTICLE = "<html><head><title>Quarterly results</title></head><body><main>" + \
    "".join(f"<p>Paragraph {i} about revenue growth and margins in the third quarter of the year.</p>" for i in range(40)) + \
    "</main></body></html>"


def _serve(rule):
    """A local server whose answer is rule(path, user_agent) -> (status, headers, body)."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            st, hdr, body = rule(self.path, self.headers.get("user-agent") or "")
            self.send_response(st)
            for k, v in {"content-type": "text/html; charset=utf-8", **hdr}.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def local(monkeypatch):
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("MH_ALLOW_PRIVATE_FETCH", "1")
    monkeypatch.delenv("MH_FETCH_ALLOW", raising=False)
    monkeypatch.delenv("MH_FETCH_DENY", raising=False)
    servers = []

    def start(rule):
        srv, base = _serve(rule)
        servers.append(srv)
        return base
    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def _browser_only(path, ua):
    """Refuses scripts: urllib's request (a Chrome user agent on Python's TLS) gets 403, Safari gets the page."""
    if "Safari" in ua and "Chrome" not in ua:
        return 200, {}, ARTICLE.encode()
    return 403, {}, b"<html><body>Access denied</body></html>"


def test_modes(monkeypatch):
    for raw, want in (("", "fallback"), ("0", "off"), ("off", "off"), ("1", "fallback"), ("on", "fallback"),
                      ("fallback", "fallback"), ("FIRST", "first"), ("nonsense", "fallback")):
        monkeypatch.setenv("MH_SHARP_FETCH", raw)
        assert SF.mode() == want, raw
    monkeypatch.delenv("MH_SHARP_FETCH")
    assert SF.mode() == "fallback" and SF.enabled()
    monkeypatch.setenv("MH_SHARP_FETCH", "off")
    assert not SF.enabled()


def test_refusals_and_bot_check_pages_count_as_blocked():
    assert SF.blocked(403, b"") and SF.blocked(429, b"") and SF.blocked(202, b"") and not SF.blocked(200, b"<p>hi</p>")
    assert SF.blocked(200, b'<div id="anubis_version">1.2</div>')
    assert SF.blocked(200, b"<html><head><title>Just a moment...</title></head></html>")
    assert SF.worth_retry(200, b"<script>x()</script>", text_len=20)
    assert not SF.worth_retry(200, b"<p>short page, no scripts</p>", text_len=20)
    assert not SF.worth_retry(200, b"<script>x()</script>", text_len=5000)


def test_off_keeps_the_plain_fetch(local, monkeypatch):
    base = local(_browser_only)
    monkeypatch.setenv("MH_SHARP_FETCH", "off")
    with pytest.raises(W.WebError, match="HTTP 403"):
        W.fetch(base + "/off", refresh=True)


def test_fallback_is_the_default_and_reads_a_page_the_plain_fetch_was_refused(local, monkeypatch):
    base = local(_browser_only)
    monkeypatch.delenv("MH_SHARP_FETCH", raising=False)
    p = W.fetch(base + "/fallback", refresh=True)
    assert p["status"] == 200 and p.get("via") == "sharp"
    assert p["title"] == "Quarterly results" and "Paragraph 39" in p["text"]


def test_first_mode_uses_it_for_every_page(local, monkeypatch):
    seen = []

    def rule(path, ua):
        seen.append(ua)
        return 200, {}, ARTICLE.encode()
    base = local(rule)
    monkeypatch.setenv("MH_SHARP_FETCH", "first")
    p = W.fetch(base + "/first", refresh=True)
    assert p.get("via") == "sharp" and len(seen) == 1 and "Safari" in seen[0] and "Chrome" not in seen[0]


def test_first_mode_falls_back_to_the_plain_fetch_when_it_cannot_load(local, monkeypatch):
    base = local(lambda path, ua: (200, {}, ARTICLE.encode()))
    monkeypatch.setenv("MH_SHARP_FETCH", "first")
    monkeypatch.setattr(SF, "get", lambda url, **k: (_ for _ in ()).throw(W.WebError("could not reach x: reset")))
    p = W.fetch(base + "/first-fails", refresh=True)
    assert "via" not in p and "Paragraph 1" in p["text"]


def test_preview_agents_get_in_when_safari_is_refused(local, monkeypatch):
    base = local(lambda path, ua: (200, {}, ARTICLE.encode()) if ua.startswith("Slackbot") else (403, {}, b"no"))
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    p = W.fetch(base + "/slack", refresh=True)
    assert p.get("via") == "sharp" and "Paragraph 5" in p["text"]


def test_a_bot_check_page_that_answers_200_is_retried(local, monkeypatch):
    def rule(path, ua):
        if "Chrome" in ua:
            return 200, {}, b'<html><body><div id="anubis_version">1</div><script>solve()</script></body></html>'
        return 200, {}, ARTICLE.encode()
    base = local(rule)
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    p = W.fetch(base + "/anubis", refresh=True)
    assert p.get("via") == "sharp" and "Paragraph 2" in p["text"]


def test_a_near_empty_scripted_page_is_retried_and_the_longer_text_kept(local, monkeypatch):
    def rule(path, ua):
        if "Chrome" in ua:
            return 200, {}, b"<html><body><div id=app></div><script src=/a.js></script></body></html>"
        return 200, {}, ARTICLE.encode()
    base = local(rule)
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    p = W.fetch(base + "/spa", refresh=True)
    assert p.get("via") == "sharp" and "Paragraph 30" in p["text"] and "note" not in p


def test_everything_refused_reports_the_plain_error(local, monkeypatch):
    base = local(lambda path, ua: (403, {}, b"no"))
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    with pytest.raises(W.WebError, match="HTTP 403"):
        W.fetch(base + "/never", refresh=True)


def test_every_redirect_hop_is_checked(local, monkeypatch):
    base = local(lambda path, ua: (302, {"location": "/end"}, b"") if path == "/start" else (200, {}, ARTICLE.encode()))
    checked = []
    real = W.check_public
    monkeypatch.setattr(W, "check_public", lambda url: (checked.append(url), real(url))[1])
    st, hdr, body, final = SF.get(base + "/start")
    assert st == 200 and final == base + "/end" and checked == [base + "/start", base + "/end"]


def test_a_redirect_to_a_local_address_is_refused(local, monkeypatch):
    base = local(lambda path, ua: (302, {"location": "http://127.0.0.1:9/admin"}, b""))

    def check(url):                                 # the first hop counts as public, the target as local
        if url.endswith("/admin"):
            raise W.WebError(f"refused {url}: 127.0.0.1 is a local or private network address")
    monkeypatch.setattr(W, "check_public", check)
    with pytest.raises(W.WebError, match="refused"):
        SF.get(base + "/go")


def test_local_addresses_are_refused_without_the_setting(local, monkeypatch):
    base = local(lambda path, ua: (200, {}, ARTICLE.encode()))
    monkeypatch.delenv("MH_ALLOW_PRIVATE_FETCH")
    with pytest.raises(W.WebError, match="refused"):
        SF.get(base + "/x")


def test_missing_package_means_off(local, monkeypatch):
    base = local(_browser_only)
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    monkeypatch.setattr(SF, "available", lambda: False)
    assert not SF.enabled()
    with pytest.raises(W.WebError, match="HTTP 403"):
        W.fetch(base + "/nopkg", refresh=True)


def test_offline_mode_sends_nothing(local, monkeypatch):
    hits = []
    base = local(lambda path, ua: (hits.append(path), (200, {}, ARTICLE.encode()))[1])
    from meshpool_harness import offline
    monkeypatch.setattr(offline, "require", lambda: (_ for _ in ()).throw(offline.NoInternet("offline")))
    with pytest.raises(offline.NoInternet):
        SF.get(base + "/off")
    assert hits == []


def test_the_setting_is_listed_with_fallback_as_default():
    from meshpool_harness import config as C
    row = next(f for f in C.FIELDS if f[0] == "MH_SHARP_FETCH")
    assert row[2] == "fallback" and "off: never" in row[3]


def test_a_search_engine_that_refuses_scripts_is_asked_again_as_safari(local, monkeypatch):
    base = local(_browser_only)
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    st, _h, body, _f = W._engine_get(base + "/search?q=x", timeout=5)
    assert st == 200 and b"Paragraph 3" in body
    monkeypatch.setenv("MH_SHARP_FETCH", "off")
    st, _h, body, _f = W._engine_get(base + "/search?q=x", timeout=5)
    assert st == 403


def test_preview_agents_are_not_used_for_search_pages(local, monkeypatch):
    agents = []
    base = local(lambda path, ua: (agents.append(ua), (403, {}, b"no"))[1])
    monkeypatch.setenv("MH_SHARP_FETCH", "fallback")
    st, _h, _b, _f = W._engine_get(base + "/search?q=y", timeout=5)
    assert st == 403 and len(agents) == 2 and not any(a.startswith(("Slackbot", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_11_1)")) for a in agents)
