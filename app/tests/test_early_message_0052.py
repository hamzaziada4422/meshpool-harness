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


# Only the last step of start-up is held back: the chat list is there and can be used, start-up is not over.
HELD = """{ const f = window.fetch; window.fetch = async (...a) => {
    if (String(a[0]).includes('/healthz')) await new Promise(r => { window.letGo = r; }); return f(...a); }; }"""


@pytest.mark.parametrize("send", [True, False])
def test_a_chat_opened_before_start_up_is_over_stays_open_and_takes_the_message(app, send):
    """Start-up ended with a new chat (or yesterday's), whatever the person had opened meanwhile: they were taken out of
    their chat, the box was emptied and the message they had sent went nowhere (seen as a lost reply on a slow computer)."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.wait_for_function("() => S.booted")
        ids = pg.evaluate("""async w => { const out = []; for (const t of ['one', 'two']) out.push((await post('/api/agent',
            {workdir: w, task: t, harness: 'meshpool-work', kind: 'cowork', mode: 'auto'})).id); return out; }""", str(app.tmp))
        pg.evaluate("id => store('last_chat', id)", ids[0])
        pg.add_init_script(HELD)
        pg.reload()
        pg.wait_for_function("() => window.letGo && S.threads.length")
        pg.evaluate("id => openThread(id)", ids[1])
        pg.fill("#input", "said early")
        if send:
            pg.keyboard.press("Enter")
        assert not pg.evaluate("() => !!S.booted")
        pg.evaluate("() => window.letGo()")
        pg.wait_for_function("() => S.booted", timeout=30000)
        assert pg.evaluate("S.cur && S.cur.id") == ids[1]
        if send:
            pg.wait_for_function("() => [...document.querySelectorAll('#col .msg-user')].some(x => x.textContent.includes('said early'))", timeout=30000)
            pg.wait_for_function("() => document.querySelector('#col .msg-ai')", timeout=30000)
            assert pg.input_value("#input") == ""
        else:
            assert pg.input_value("#input") == "said early"
        assert pg.errors == [], pg.errors
        b.close()


def test_a_page_opened_before_start_up_is_over_stays_open(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.wait_for_function("() => S.booted")
        pg.add_init_script(HELD)
        pg.reload()
        pg.wait_for_function("() => window.letGo && S.threads.length")
        pg.evaluate("() => goPage('plugins')")
        view = pg.evaluate("S.view")
        assert view == "page"
        pg.evaluate("() => window.letGo()")
        pg.wait_for_function("() => S.booted", timeout=30000)
        assert pg.evaluate("S.view") == view and pg.errors == [], pg.errors
        b.close()
