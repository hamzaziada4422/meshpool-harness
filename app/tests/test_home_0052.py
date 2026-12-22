"""The home page, the chat list by day, and windows that close softly (0.0.52, from a design review)."""
from __future__ import annotations

import pytest

from test_ws09_ui import _make_chat, app, page  # noqa: F401 - app and page are fixtures


def _home(page):  # noqa: F811
    page.evaluate("() => { S.mode = 'chat'; }")
    page.click("#newThread")
    page.wait_for_function("() => $('#app').classList.contains('homeview') && $('#col .hero')", timeout=10000)


TOP = "() => Math.round($('#composer').getBoundingClientRect().top)"


@pytest.mark.parametrize("height", [900, 640])
def test_nothing_on_the_home_page_moves_the_message_box(page, app, height):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": height})
    _home(page)
    page.evaluate("() => { $('#homeBelow').innerHTML = ''; }")
    bare = page.evaluate(TOP)
    page.evaluate("() => { $('#homeBelow').innerHTML = '<div class=\"setupcard\" style=\"height:400px\"></div>'; }")
    assert page.evaluate(TOP) == bare
    page.fill("#input", "one\ntwo\nthree\nfour")
    assert abs(page.evaluate(TOP) - bare) <= 1                                   # it grows down, not up
    box = page.evaluate("() => { const b = $('#composer').getBoundingClientRect(); return [b.top, b.bottom, innerHeight]; }")
    assert box[0] < box[2] * .45 and box[1] < box[2], box
    page.fill("#input", "")


def test_the_message_box_glides_from_home_to_a_chat(page, app):  # noqa: F811
    cid = _make_chat(app)
    page.evaluate("() => loadThreads()")
    _home(page)
    seen = page.evaluate("""async id => { const y = () => Math.round($('.composer-wrap').getBoundingClientRect().top), out = [y()], t0 = performance.now(); openThread(id);
        while (performance.now() - t0 < 1500) { await new Promise(r => requestAnimationFrame(r)); const n = y(); if (n !== out[out.length - 1]) out.push(n); } return out; }""", cid)
    assert seen == sorted(seen) and len(seen) >= 4 and seen[-1] - seen[0] > 100, seen        # one way, in steps, never back


def test_chats_are_grouped_by_the_day_they_were_used(page, app):  # noqa: F811
    got = page.evaluate("""() => { const t0 = new Date().setHours(0, 0, 0, 0) / 1000, day = 86400;
        S.threads = [0, 0, 1, 3, 20, 90].map((d, i) => ({id: 'd' + i, title: 'Chat ' + i, kind: 'chat', updated: t0 - d * day + 43200 - i, state: 'idle'}));
        S.mode = 'chat'; renderSide(); return $$('#sideList .threads > li').map(x => x.textContent.trim()); }""")
    assert got == ["Today", "Chat 0", "Chat 1", "Yesterday", "Chat 2", "Previous 7 days", "Chat 3", "Previous 30 days", "Chat 4", "Older", "Chat 5"], got
    one = page.evaluate("() => { S.threads = S.threads.slice(0, 2); renderSide(); return $$('#sideList .tday').length; }")
    assert one == 0                                                             # one group needs no name


def test_settings_closes_softly_and_is_out_of_reach_at_once(page, app):  # noqa: F811
    page.evaluate("() => openSettings('appearance')")
    page.wait_for_selector("#apSteps", state="visible")
    got = page.evaluate("() => { closeSettings(); const g = $('.scrim-bye'); return {ghost: !!g, inert: g?.inert, found: !!$('#apSteps') || !!$('.scrim')}; }")
    assert got == {"ghost": True, "inert": True, "found": False}, got
    page.wait_for_function("() => !$('.scrim-bye')", timeout=2000)
    page.evaluate("() => { openSettings('appearance'); closeSettings(); openSettings('appearance'); }")
    page.wait_for_timeout(300)
    assert page.evaluate("() => $$('.modal').length") == 1
    page.evaluate("() => closeSettings()")


def test_a_chat_that_takes_a_moment_shows_its_shape_not_an_empty_page(page, app):  # noqa: F811
    import time
    cid = _make_chat(app)
    page.evaluate("() => newThread()")
    page.route(f"**/api/agent/{cid}*", lambda r: (time.sleep(1.2), r.continue_()))
    page.evaluate("id => { openThread(id); }", cid)
    page.wait_for_selector("#col .note.opening .sk-bar", timeout=1100)
    page.wait_for_selector("#col .msg-ai", timeout=15000)
    assert not page.locator("#col .note.opening").count()
