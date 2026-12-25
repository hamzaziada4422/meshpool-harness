"""A page scrolls by what the wheel turns and nothing else (0.0.54). The owner, on Plugins: "the scroll is still broken, it keeps jumping".
Pages and chats scroll in one box, and "stay at the newest message" was at work on the pages too: after the end of a page, or
straight from a chat, 60 pixels of wheel threw Plugins 1,045 pixels down to its last line. testkit/wheel_audit.js turns the wheel
over every page, tab, Settings section, preview and panel, in Chromium and in WebKit."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("scroll"), _port(), _port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1000, 420)
        pg.fill("#input", "Say hello")
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && !S.cur.working && document.querySelector('.msg-ai')", timeout=60000)
        yield pg
        b.close()
    app.stop()


TOP = "() => document.querySelector('#conv').scrollTop"


def _wheel(pg, by):
    was = pg.evaluate(TOP)
    pg.mouse.wheel(0, by)
    pg.evaluate("""() => new Promise(done => { const e = document.querySelector('#conv'); let last = -1, same = 0, n = 0;
      const tick = () => { same = e.scrollTop === last ? same + 1 : 0; last = e.scrollTop; same > 5 || ++n > 120 ? done() : requestAnimationFrame(tick); }; tick(); })""")
    return pg.evaluate(TOP) - was


@pytest.mark.parametrize("name", ["plugins", "memory", "scheduled"])
@pytest.mark.parametrize("before", ["from a chat that follows its end", "after the end of the page"])
def test_a_small_turn_moves_a_page_by_that_much(page, name, before):
    page.evaluate("() => openThread(S.threads[0].id)")
    page.wait_for_function("() => S.view === 'chat' && S.cur")
    page.evaluate("() => { S.pinned = true; }")
    page.evaluate("n => goPage(n)", name)
    page.wait_for_function("n => S.view !== 'chat'", arg=name)
    page.wait_for_timeout(500)
    # as long as a page with many entries, whatever this home holds
    page.evaluate("() => { const e = document.createElement('div'); e.innerHTML = '<p style=\"height:40px;margin:0\">x</p>'.repeat(60); document.querySelector('#col').append(e); }")
    page.mouse.move(640, 300)
    page.evaluate("() => { document.querySelector('#conv').scrollTop = 0; }")
    page.wait_for_timeout(150)
    if before.startswith("after"):
        assert _wheel(page, 100000) > 1000
        assert _wheel(page, -600) == pytest.approx(-600, abs=2)
    for by in (60, 60, -40, 20, 3):
        assert _wheel(page, by) == pytest.approx(by, abs=1.5), (name, before, by)
    assert page.locator(".jumpdown").first.is_hidden(), "the way to the newest message is for a chat"


def test_a_chat_still_follows_its_newest_message(page):
    page.evaluate("() => openThread(S.threads[0].id)")
    page.wait_for_function("() => S.view === 'chat' && S.cur && document.querySelector('.msg-ai')")
    page.fill("#input", "Write a long answer with many lines")
    page.click("#sendBtn")
    page.wait_for_function("() => S.cur && !S.cur.working && document.querySelectorAll('.msg-user').length >= 2", timeout=60000)
    page.wait_for_timeout(500)
    assert page.evaluate("() => { const e = document.querySelector('#conv'); return e.scrollHeight - e.scrollTop - e.clientHeight; }") <= 40


def test_a_picture_on_the_start_page_does_not_move_under_the_pointer(page):
    page.evaluate("() => { store('firstrun_done', true); document.querySelector('.firstcards')?.remove(); newThread(); setMode('chat'); }")
    page.set_viewport_size({"width": 1000, "height": 800})
    page.wait_for_selector(".examples img", timeout=8000)
    where = "() => document.querySelector('.examples img').getBoundingClientRect().top - document.querySelector('.examples').getBoundingClientRect().top"
    page.mouse.move(1, 1)
    was = page.evaluate(where)
    page.hover(".examples img")
    page.wait_for_timeout(500)
    assert page.evaluate(where) == was


def test_the_fade_above_the_message_box_leaves_its_top_line(page):
    """In a chat scrolled up, and on a project, the fade that softens the text above the message box was drawn over the box's own
    top line and its focus ring."""
    import io

    from PIL import Image
    page.evaluate("() => openThread(S.threads[0].id)")
    page.wait_for_function("() => S.view === 'chat' && S.cur && document.querySelector('.msg-ai')")
    page.set_viewport_size({"width": 1000, "height": 420})
    page.mouse.move(500, 150)

    def line():
        page.wait_for_timeout(400)
        r = page.evaluate("() => { const b = document.querySelector('.composer').getBoundingClientRect(); return [b.left + b.width / 2, b.top]; }")
        im = Image.open(io.BytesIO(page.screenshot(clip={"x": r[0], "y": round(r[1]) - 4, "width": 4, "height": 8}))).convert("L")
        return [im.getpixel((1, y)) for y in range(im.height)]
    page.evaluate("() => { document.activeElement.blur(); const c = document.querySelector('#conv'); c.scrollTop = c.scrollHeight; }")
    at_end = line()
    assert min(at_end) < 250, at_end
    _wheel(page, -200)
    page.wait_for_selector(".composer-wrap.jd-on", timeout=5000)
    assert min(line()) <= min(at_end) + 2
    assert page.evaluate("() => getComputedStyle(document.querySelector('.composer-wrap'), '::before').content") == '""', "the fade is there"
