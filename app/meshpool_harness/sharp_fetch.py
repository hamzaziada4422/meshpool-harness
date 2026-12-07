"""Page loading that gets past bot checks, adapted from sharp-search (https://github.com/Belluxx/sharp-search, MIT,
Copyright (c) 2026 Belluxx; see THIRD_PARTY_NOTICES.md).

Plain urllib looks like a script to a site's bot protection: its TLS handshake is Python's, not a browser's, so sites
behind Cloudflare, Akamai, AWS WAF or Anubis answer 403, 429 or a challenge page. This loader sends the request with
Safari's TLS and HTTP/2 fingerprint (curl_cffi). When the site still refuses, it asks again as the link previews of
Slack and iMessage, which many sites serve on purpose. What is taken from sharp-search: the impersonated session, the
list of refusal answers and bot-check marks, the two preview user agents, and pinning curl to a checked address. The
page text is still made by web.html_to_text, so a page reads the same whichever loader fetched it. sharp-search's
JavaScript challenge solver (Deno and happy-dom) and its SearXNG search are not used: web.py already takes a
SearXNG address in Settings.

MH_SHARP_FETCH picks when it is used:
  off       never
  fallback  (the default) only when the plain fetch was refused, hit a bot check, failed to connect, or got a
            near-empty page; search engines' result pages are asked for again as Safari when refused
  first     for every page, falling back to the plain fetch when it fails
Needs the curl_cffi package; without it every mode acts as off.
"""
# Parts of this file are adapted from sharp-search (src/fetch.py, commit 980a0d1), under this licence:
#
# MIT License
#
# Copyright (c) 2026 Belluxx
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
import urllib.parse
import urllib.request

MODES = ("off", "fallback", "first")
MAX_REDIRECTS = 5
# 202 and 405 are AWS WAF's challenge and CAPTCHA.
REFUSALS = {202, 401, 403, 405, 429, 503}
# Anubis and Akamai answer 200 with a check page; Cloudflare's interstitial too, on some plans.
BOT_CHECKS = (b'id="anubis_version"', b'id="sec-if-cpt-container"', b"cf-browser-verification",
              b"/cdn-cgi/challenge-platform/", b"<title>Just a moment...</title>")
# The link previews of Slack and iMessage, which sites often let through.
AGENTS = (
    "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_11_1) AppleWebKit/601.2.4 (KHTML, like Gecko) Version/9.0.1 "
    "Safari/601.2.4 facebookexternalhit/1.1 Facebot Twitterbot/1.0",
)


def mode() -> str:
    m = os.environ.get("MH_SHARP_FETCH", "").strip().lower()
    m = {"1": "fallback", "on": "fallback", "true": "fallback", "yes": "fallback", "0": "off", "": "fallback"}.get(m, m)
    return m if m in MODES else "fallback"


def available() -> bool:
    try:
        import curl_cffi  # noqa: F401
        return True
    except Exception:                                      # noqa: BLE001 - a broken wheel counts as missing
        return False


def enabled() -> bool:
    return mode() in ("fallback", "first") and available()


def blocked(status: int, body: bytes) -> bool:
    """Whether an answer looks like bot protection rather than the page."""
    return status in REFUSALS or any(m in body[:200_000] for m in BOT_CHECKS)


def _verify():
    """A CA file the user's system set for Python tools (a company proxy's), else curl_cffi's own bundle."""
    for k in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        p = os.environ.get(k, "")
        if p and os.path.isfile(p):
            return p
    return True


def _pin(session, url: str) -> None:
    """Point curl at an address checked here, so that a changed DNS answer cannot reach a local service. Behind a
    proxy the proxy resolves the name, as in web.check_public."""
    from meshpool_harness import web
    from curl_cffi import CurlOpt
    from curl_cffi._wrapper import ffi, lib
    session.curl_options = {}
    u = urllib.parse.urlsplit(url)
    scheme, host = u.scheme.lower(), (u.hostname or "").rstrip(".").lower()
    if web._private_allowed() or (urllib.request.getproxies().get(scheme) and not urllib.request.proxy_bypass(host)):
        return
    port = u.port or (443 if scheme == "https" else 80)
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
        return                                             # a literal address, already checked by check_public
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise web.WebError(f"could not reach {host}: {e}")
    ips = [str(i[4][0]).split("%", 1)[0] for i in infos]
    for ip in ips:
        web._check_ip(url, host, ipaddress.ip_address(ip))
    ip = min(ips, key=lambda a: ":" in a)                  # IPv4 first: many networks have no IPv6 route
    pinned = lib.curl_slist_append(ffi.NULL, f"{host}:{port}:{f'[{ip}]' if ':' in ip else ip}:{port}".encode())
    session.curl_options = {CurlOpt.CONNECT_TO: ffi.gc(pinned, lib.curl_slist_free_all)}


def _load(session, url: str, deadline: float, limit: int) -> tuple[int, dict, bytes, str]:
    """One GET, following redirects here so that every hop is checked like the first."""
    from meshpool_harness import web
    for _ in range(MAX_REDIRECTS + 1):
        web.check_public(url)
        _pin(session, url)
        left = deadline - time.monotonic()
        if left <= 0:
            raise web.WebError(f"could not reach {urllib.parse.urlsplit(url).netloc}: timed out")
        try:
            r = session.get(url, timeout=max(1.0, left), allow_redirects=False, stream=True, verify=_verify())
        except Exception as e:                             # noqa: BLE001 - curl errors have many classes
            raise web.WebError(f"could not reach {urllib.parse.urlsplit(url).netloc or url}: "
                               f"{str(e).split('. See ')[0]}")
        loc = r.headers.get("location")
        if r.status_code in (301, 302, 303, 307, 308) and loc:
            r.close()
            url = urllib.parse.urljoin(url, loc)
            continue
        try:
            body = b""
            for chunk in r.iter_content():
                body += chunk
                if len(body) >= limit or time.monotonic() > deadline:
                    break
        except Exception as e:                             # noqa: BLE001
            if not body:
                raise web.WebError(f"could not read {url}: {str(e).split('. See ')[0]}")
        finally:
            r.close()
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, body[:limit], url
    raise web.WebError(f"too many redirects from {urllib.parse.urlsplit(url).netloc or url}")


def get(url: str, timeout: float = 30, limit: int = 8_000_000) -> tuple[int, dict, bytes, str]:
    """(status, headers, body, final url) like web._get, from a browser-like client. Raises web.WebError when it cannot
    load the page at all. A refused first answer is tried again with the preview user agents; the longest answer that
    is not a refusal wins, else the first answer is returned as it came. On a 7 December 2026 run from a home connection (testkit/sharp_fetch_bench.py),
    the plain fetch read 7 of 61 bot-protected pages, fallback 32 and first 32."""
    from meshpool_harness import offline, web
    offline.require()
    if not available():
        raise web.WebError("the bot-check loader needs the curl_cffi package")
    from curl_cffi import requests as creq
    deadline = time.monotonic() + timeout
    first = err = None
    try:
        with creq.Session(impersonate="safari") as s:
            first = _load(s, url, deadline, limit)
        if not blocked(first[0], first[2]):
            return first
    except web.WebError as e:
        if str(e).startswith("refused"):
            raise
        err = e
    best = None
    for agent in AGENTS:
        if time.monotonic() > deadline:
            break
        try:
            with creq.Session(headers={"user-agent": agent}) as s:
                got = _load(s, url, deadline, limit)
        except web.WebError:
            continue
        if not blocked(got[0], got[2]) and (best is None or len(got[2]) > len(best[2])):
            best = got
    if best:
        return best
    if first:
        return first
    raise err or web.WebError(f"could not reach {url}")


def browser_get(url: str, timeout: float = 15, limit: int = 4_000_000) -> tuple[int, dict, bytes, str]:
    """One GET as Safari, without the preview agents: for search engines' result pages, which show previews nothing."""
    from meshpool_harness import offline, web
    offline.require()
    if not available():
        raise web.WebError("the bot-check loader needs the curl_cffi package")
    from curl_cffi import requests as creq
    with creq.Session(impersonate="safari") as s:
        return _load(s, url, time.monotonic() + timeout, limit)


_SPARSE = re.compile(rb"<script", re.I)


def worth_retry(status: int, body: bytes, text_len: int | None = None) -> bool:
    """Fallback mode: whether a plain fetch's answer should be tried again here. A page with scripts and almost no
    text is often a JavaScript bot check."""
    if blocked(status, body):
        return True
    return text_len is not None and text_len < 250 and bool(_SPARSE.search(body[:400_000]))
