"""What the page shows can be trusted (0.0.52, from a design review): never another chat under this one's name, a page that
goes on after meshpool was started again, notes that do not lie on the controls, and a long paste that stays small."""
from __future__ import annotations

from test_ws09_ui import _make_chat, _open, app, page  # noqa: F401 - app and page are fixtures


def test_a_chat_that_cannot_be_opened_does_not_show_the_one_before(page, app):  # noqa: F811
    one, two = _make_chat(app, "The first question"), _make_chat(app, "The second question")
    _open(page, one)
    page.wait_for_function("() => /The first question/.test($('#col').textContent) && !S.cur.stage")
    page.route(f"**/api/agent/{two}?**", lambda r: r.abort())
    page.evaluate("id => { loadThreads(); openThread(id); }", two)
    page.wait_for_selector("#col > .noopen button", timeout=8000)
    assert "The first question" not in page.inner_text("#col")
    assert "could not be opened" in page.inner_text("#col")
    page.unroute(f"**/api/agent/{two}?**")
    page.click("#col > .noopen button")
    page.wait_for_function("() => /The second question/.test($('#col').textContent)", timeout=15000)
    assert page.locator(".noopen").count() == 0
    assert page.errors == [], page.errors


def test_a_slow_chat_leaves_an_empty_page_not_the_other_chat(page, app):  # noqa: F811
    one, two = _make_chat(app, "The first question"), _make_chat(app, "The second question")
    _open(page, one)
    page.wait_for_function("() => /The first question/.test($('#col').textContent) && !S.cur.stage")
    held = []
    hold = lambda r: held.append(r)  # noqa: E731
    page.route(f"**/api/agent/{two}?**", hold)
    page.evaluate("id => openThread(id)", two)
    page.wait_for_selector("#col > .note.opening", timeout=5000)
    assert "The first question" not in page.inner_text("#col")
    page.unroute(f"**/api/agent/{two}?**", hold)
    page.evaluate("() => { clearTimeout(S.cur.pollT); poll(); }")                       # the request that hung is asked again
    page.wait_for_function("() => /The second question/.test($('#col').textContent)", timeout=15000)
    assert page.locator(".note.opening").count() == 0


def test_the_page_goes_on_after_meshpool_was_started_again(page, app):  # noqa: F811
    cid = _make_chat(app)
    _open(page, cid)
    page.wait_for_function("() => S.cur && !S.cur.busy && $('#col .turnfoot')", timeout=30000)
    old = page.evaluate("MP.token")
    page.fill("#input", "half a sentence")
    app["stop"]()
    app["start"]()
    assert app["token"] != old
    page.evaluate("() => { clearTimeout(S.cur.pollT); return poll(); }")
    page.wait_for_function("old => MP.token !== old && !$('#pollErr') && !S.cur.fails", arg=old, timeout=20000)
    assert page.input_value("#input") == "half a sentence"                          # nothing was reloaded
    page.evaluate("() => openSettings()")
    page.wait_for_selector(".modal", timeout=10000)
    assert "forbidden" not in page.inner_text("body")


def test_a_note_sits_over_the_message_box_and_does_not_follow(page, app):  # noqa: F811
    one, two = _make_chat(app, "The first question"), _make_chat(app, "The second question")
    _open(page, one)
    got = page.evaluate("""() => { toast('One thing'); toast('Another'); toast('Kept', 9000, {label: 'Undo', fn() {}});
        const b = $('#toasts').getBoundingClientRect(), c = $('.composer-wrap').getBoundingClientRect(), t = $('#topbar').getBoundingClientRect(), m = $('#main').getBoundingClientRect();
        return {over: b.bottom <= c.top, under: b.top >= t.bottom, mid: Math.abs((b.left + b.right) / 2 - (m.left + m.right) / 2), n: $$('#toasts .toast:not(.out)').length}; }""")
    assert got["over"] and got["under"] and got["mid"] < 2 and got["n"] == 2, got
    page.wait_for_timeout(1200)
    page.evaluate("id => openThread(id)", two)
    page.wait_for_timeout(500)
    assert page.evaluate("$$('#toasts .toast').map(t => t.firstChild.nodeValue)") == ["Kept"]


def test_a_long_paste_is_one_line_in_the_message(page, app):  # noqa: F811
    cid = _make_chat(app)
    _open(page, cid)
    page.wait_for_function("() => S.cur && !S.cur.stage && $('#col .msg-user')", timeout=30000)
    got = page.evaluate("""() => { const many = Array.from({length: 900}, (_, i) => 'row ' + i).join('\\n');
        const put = t => { const d = document.createElement('div'); d.className = 'msg-user'; d.innerHTML = `<div class="b">${userBody(t)}</div>`; $('#col').appendChild(d); return d; };
        const a = put('Sum this up\\n\\n[Pasted text 1 (900 lines)]\\n```\\n' + many + '\\n```'), b = put(many), c = put('two\\nlines');
        const open = () => $('.umore', b).click(), h = b.offsetHeight; open();
        return {paste: a.offsetHeight, name: $('summary', a).textContent, words: $('.b', a).firstChild.textContent, all: $('pre', a).textContent.split('\\n').length,
                long: h, opened: b.offsetHeight, plain: c.innerHTML}; }""")
    assert got["paste"] < 120 and got["name"] == "Pasted text 1 (900 lines)" and got["words"] == "Sum this up" and got["all"] == 900, got
    assert got["long"] < 320 and got["opened"] > 5000, got
    assert got["plain"] == '<div class="b">two\nlines</div>', got
    assert page.errors == [], page.errors
