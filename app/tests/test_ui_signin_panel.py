"""The sign-in panel closed with its X is closed for good (UXCONNECT 3); Progress in Chat lists what still runs in the
background, with a way to stop it (UXFILES 11); a chat in the list is a link for a screen reader (UXSIDEBAR 9)."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("signin"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        pg.fill("#input", "hello there")
        pg.keyboard.press("Enter")
        pg.wait_for_function("() => S.cur?.view?.state === 'idle' && document.querySelector('#col .msg-ai')", timeout=60000)
        yield pg
        b.close()
    app.stop()


def test_the_x_ends_the_sign_in(page):
    closed = []
    page.on("request", lambda r: closed.append(r.url) if r.url.endswith("/api/browser/close") else None)
    page.evaluate("() => showSignIn()")
    page.wait_for_selector("#bDone")
    page.click("#pclose")
    page.wait_for_function("() => !S.panel")
    assert page.evaluate("() => [BRW.src, S.panelWas]") == ["chat", None] and len(closed) == 1
    page.evaluate("() => { goPage('projects'); }")
    page.evaluate("() => openThread(S.threads[0].id)")
    page.wait_for_timeout(400)
    assert page.evaluate("() => S.panel") is None and page.errors == []


def test_progress_lists_what_runs_in_the_background(page):
    page.route("**/api/session/*/panel?only=background", lambda r: r.fulfill(json={"background": {"running": [
        {"kind": "terminal", "id": "t1", "title": "npm run dev", "elapsed": 65}], "finished": 0}}))
    stopped = []
    page.route("**/bg/stop", lambda r: (stopped.append(r.request.post_data_json), r.fulfill(json={"ok": True})))
    page.evaluate("() => togglePanel('progress', true)")
    page.wait_for_selector("#pgBg:not([hidden]) [data-stop]")
    assert "npm run dev" in page.inner_text("#pgBg") and "Running in the background" in page.inner_text("#pgBg")
    page.click("#pgBg [data-stop]")
    page.wait_for_timeout(300)
    assert stopped == [{"kind": "terminal", "id": "t1"}]
    page.unroute("**/api/session/*/panel?only=background")
    page.evaluate("() => progressBg(S.cur.id)")
    page.wait_for_selector("#pgBg", state="hidden")
    assert page.errors == []


def test_a_chat_in_the_list_is_a_link(page):
    row = page.evaluate("() => { const e = document.querySelector('.th.on'); return [e.getAttribute('role'), e.getAttribute('aria-current')]; }")
    assert row == ["link", "page"]
