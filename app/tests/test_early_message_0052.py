"""A message typed while the app is still starting (0.0.52). On a slow computer the message box was there seconds before
start-up was over; what was typed or sent in that time was cleared when the first chat opened."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

SLOW = """{ const f = window.fetch; window.fetch = async (...a) => {
    if (!sessionStorage.getItem('fast')) await new Promise(r => setTimeout(r, 1200)); return f(...a); }; }"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mock = _port()
    a = App(tmp_path_factory.mktemp("early"), _port(), mock, extra_env={"MESHPOOL_BASE_URL": f"http://127.0.0.1:{mock}/v1",
                                                                       "MESHPOOL_API_KEY": "test-key-1234"})
    yield a
    a.stop()


@pytest.mark.parametrize("send", [True, False])
@pytest.mark.parametrize("before", [False, True])
def test_words_typed_during_a_slow_start_are_kept_and_sent(app, before, send):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.wait_for_function("() => S.booted")
        last = ""
        if before:                                       # an earlier chat would open at start-up
            pg.fill("#input", "the chat of yesterday")
            pg.keyboard.press("Enter")
            pg.wait_for_function("() => S.cur && S.cur.id && document.querySelector('.msg-user')", timeout=60000)
            last = pg.evaluate("S.cur.id")
        pg.add_init_script(SLOW)
        pg.reload()
        pg.wait_for_selector("#input")
        assert not pg.evaluate("() => !!S.booted")
        pg.fill("#input", "typed early")
        if send:
            pg.keyboard.press("Enter")
        pg.wait_for_function("() => S.booted", timeout=60000)
        pg.evaluate("() => sessionStorage.setItem('fast', '1')")
        if send:
            pg.wait_for_function("() => S.cur && [...document.querySelectorAll('.msg-user')].some(x => x.textContent.includes('typed early'))", timeout=30000)
            assert pg.evaluate("S.cur.id") != last and pg.input_value("#input") == ""
        else:
            pg.wait_for_timeout(1500)
            assert pg.evaluate("() => [S.cur && S.cur.id, $('#input').value]") == [None, "typed early"]
        assert pg.errors == [], pg.errors
        b.close()
