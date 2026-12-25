"""The interface is in English for everyone (0.0.54): no choice of language in Settings, in its search or on the sign-in screen, and
a choice of Arabic from an older version gives English. Arabic a person writes or asks for is as before: their words, the
answer and the files run from the right."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def app(tmp_path):
    mock = _port()
    a = App(tmp_path, _port(), mock, extra_env={"MESHPOOL_BASE_URL": f"http://127.0.0.1:{mock}/v1",
                                                "MESHPOOL_API_KEY": "test-key-1234", "MH_UI_LANG": "ar"})   # chosen in 0.0.53
    a.api("/api/settings", {"values": {"MH_UI_LANG": "ar"}})
    yield a
    a.stop()


def _lang(pg):
    return pg.evaluate("[document.documentElement.lang, document.documentElement.dir, MP_LANG]")


def test_an_old_choice_of_arabic_gives_english_and_no_setting_offers_it(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        assert _lang(pg) == ["en", "ltr", "en"]
        assert "MH_UI_LANG" not in str(app.api("/api/settings"))
        pg.evaluate("() => openSettings('appearance')")
        pg.wait_for_selector("#apSize")
        assert pg.evaluate("() => /[\u0600-\u06ff]|Arabic/.test($('.modal, .setpage, #col')?.innerText || document.body.innerText)") is False
        assert pg.locator("#apLang").count() == 0
        for words in ("Arabic", "العربية"):
            pg.fill("#mnavq", words)
            assert pg.evaluate("() => $$('.mnav [data-g]').filter(x => !x.hidden).map(x => x.dataset.g)") == [], words
        assert pg.errors == [], pg.errors
        b.close()


def test_the_sign_in_screen_is_in_english_with_no_choice(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.evaluate("() => { store('onbFull', 1); showOnboarding(); }")
        pg.wait_for_selector("#oMpSign")
        assert pg.locator(".onb-lang").count() == 0
        assert pg.evaluate("() => /[\u0600-\u06ff]/.test($('#onb').innerText)") is False
        b.close()


def test_what_a_person_writes_in_arabic_still_runs_from_the_right(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.fill("#input", "لخص هذا التقرير الطويل عن مبيعات الربع الثالث من فضلك ثم قارنه بالربع الثاني")
        assert pg.evaluate("() => getComputedStyle($('#input')).direction") == "rtl"
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && !S.cur.working && $('.msg-ai')", timeout=60000)
        # where the first letter and the last are drawn: from the right in the message, in the list and above the chat
        run = """q => { const e = [...document.querySelectorAll(q)].find(x => x.textContent.includes('لخص')), w = document.createTreeWalker(e, 4); let t;
          while ((t = w.nextNode()) && !t.data.includes('لخص')); const k = t.data.indexOf('لخص'), at = i => { const r = document.createRange(); r.setStart(t, i); r.setEnd(t, i + 1); return r.getBoundingClientRect(); };
          const first = at(k), box = e.getBoundingClientRect(); return [first.x > at(k + 6).x, first.right <= box.right + 1]; }"""
        for q in (".msg-user .b", "#side .th .tt", "#ttl"):
            pg.wait_for_function("q => [...document.querySelectorAll(q)].some(x => x.textContent.includes('لخص'))", arg=q, timeout=10000)
            assert pg.evaluate(run, q) == [True, True], q
        # the open chat's menu button does not cover the first word
        assert pg.evaluate("""() => { const li = document.querySelector('#side .th.on'), e = li.querySelector('.tt'), r = document.createRange(), t = e.firstChild; r.setStart(t, 0); r.setEnd(t, 1);
          return r.getBoundingClientRect().right <= li.querySelector('.more').getBoundingClientRect().left && getComputedStyle(e).maskImage === 'none'; }""")
        assert _lang(pg) == ["en", "ltr", "en"]
        b.close()


def test_words_typed_while_the_app_starts_stay_in_a_new_chat(app):
    """The start-up line this shared with the change of language is still there for a draft."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.fill("#input", "what is two plus two")
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && !S.cur.working && $('.msg-ai')", timeout=60000)
        pg.evaluate("() => newThread()")
        pg.fill("#input", "half a thought")
        pg.reload()
        pg.wait_for_function("() => typeof S !== 'undefined' && S.booted", timeout=40000)
        assert pg.input_value("#input") == "half a thought" or pg.evaluate("() => { newThread(); return $('#input').value; }") == "half a thought"
        assert pg.errors == [], pg.errors
        b.close()
