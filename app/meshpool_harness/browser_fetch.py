"""Last resort for a page that plain requests cannot read: render it in meshpool's own headless Chromium.

Some sites answer a script with 403 whatever its TLS fingerprint (Cloudflare and DataDome checks that run JavaScript), and
others send an empty shell that a script fills in (price pages, investor-relations sites). A real browser gets through
many of them. It is slow (a few seconds), so web.fetch asks for it only after the plain request and the Safari-like
request both failed or came back empty. One page at a time; the browser is closed after each page.

MH_BROWSER_FETCH: 1 (default) or 0. Needs Playwright and a Chromium (the app carries them); without them it does nothing.
Every request the page makes is checked like any fetch: nothing on a local or private address is loaded.
"""
from __future__ import annotations

import os
import threading
import urllib.parse

from meshpool_harness.web import swallowed

_ONE = threading.Lock()
_HOSTS: dict[str, bool] = {}
HEAVY = {"image", "media", "font", "stylesheet"}


def enabled() -> bool:
    # MH_BROWSER_FETCH: 0 stops fetch_url from rendering a page it cannot read in the app's own headless Chromium.
    if os.environ.get("MH_BROWSER_FETCH", "1").strip().lower() in ("0", "off", "no", "false"):
        return False
    from meshpool_harness import offline
    return not offline.blocked()


def _public(url: str) -> bool:
    from meshpool_harness import web
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if url.startswith(("data:", "blob:", "about:")):
        return True
    if host not in _HOSTS:
        try:
            web.check_public(url)
            _HOSTS[host] = True
        except web.WebError:
            _HOSTS[host] = False
    return _HOSTS[host]


def render(url: str, timeout: float = 25.0) -> tuple[str, str, int] | None:
    """(final url, html, status) of the page after its scripts ran, or None when no browser can be started or the page
    did not load. Raises nothing."""
    if not enabled():
        return None
    try:
        from playwright.sync_api import sync_playwright
        from meshpool_harness import browser_use as BU
    except Exception:                                      # noqa: BLE001 - Playwright is optional
        return None
    if not _ONE.acquire(timeout=max(timeout * 6, 150)):   # parallel readers queue for the one browser; a short wait lost the pages
        return None
    try:
        with sync_playwright() as pw:
            browser = BU.launch_chromium(pw, headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")

                def gate(route):
                    req = route.request
                    if req.resource_type in HEAVY or not _public(req.url):
                        return route.abort()
                    return route.continue_()
                ctx.route("**/*", gate)
                page = ctx.new_page()
                page.set_default_timeout(int(timeout * 1000))
                resp = page.goto(url, wait_until="domcontentloaded", timeout=int(timeout * 1000))
                try:                                       # a challenge page redirects itself, a price page fills in
                    page.wait_for_load_state("networkidle", timeout=6000)
                except Exception as _e:                    # noqa: BLE001 - chatty pages never go idle: take what is there
                    swallowed(_e, "browser_fetch.idle")
                html = page.content()
                return page.url, html, resp.status if resp else 200
            finally:
                try:
                    browser.close()
                except Exception as _e:                    # noqa: BLE001 - already gone
                    swallowed(_e, "browser_fetch.close")
    except Exception:                                      # noqa: BLE001 - any browser failure means "not available"
        return None
    finally:
        _ONE.release()
