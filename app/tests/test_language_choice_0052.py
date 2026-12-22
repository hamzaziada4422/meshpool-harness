"""Choosing the language (0.0.52): a plain choice in Settings, Appearance and on the sign-in screen, each language named in
its own words, found by searching Settings in either language. The page reloads by itself and comes back to the same
chat, with the draft and a running chat as they were."""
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
                                                         "MESHPOOL_API_KEY": "test-key-1234"})   # conftest points both nowhere
    yield a
    a.stop()


def _lang(pg):
    return pg.evaluate("[document.documentElement.lang, document.documentElement.dir]")


def _reloaded(pg, want):
    pg.wait_for_function("w => document.documentElement.lang === w && typeof S !== 'undefined' && S.booted", arg=want, timeout=30000)


def test_settings_finds_and_changes_the_language_and_keeps_the_draft(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.fill("#input", "what is two plus two")
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && !S.cur.working && document.querySelector('.msg-ai')", timeout=60000)
        first = pg.evaluate("S.cur.id")
        pg.evaluate("() => newThread()")
        pg.fill("#input", "half a thought")                        # a new chat's draft, while another chat was the last one open
        for words in ("language", "Arabic", "لغة", "العربية"):
            pg.evaluate("() => openSettings('profile')")
            pg.fill("#mnavq", words)
            shown = pg.evaluate("() => $$('.mnav [data-g]').filter(x => !x.hidden).map(x => x.dataset.g)")
            assert "appearance" in shown, (words, shown)
        pg.evaluate("() => $('.mnav [data-g=appearance]').click()")
        pg.wait_for_selector("#apLang")
        assert pg.evaluate("() => [...$('#apLang').options].map(o => o.textContent)") == ["English", "العربية"]
        pg.select_option("#apLang", "ar")
        _reloaded(pg, "ar")
        assert _lang(pg) == ["ar", "rtl"]
        assert pg.evaluate("() => [S.cur, $('#input').value]") == [None, "half a thought"]
        pg.wait_for_selector("#apLang")                            # Settings comes back on the same page, to change it back
        pg.evaluate("id => { closeSettings(); return openThread(id); }", first)
        pg.fill("#input", "a reply not sent")
        pg.evaluate("() => openSettings('appearance')")
        pg.select_option("#apLang", "en")
        _reloaded(pg, "en")
        pg.wait_for_function("id => S.cur && S.cur.id === id", arg=first)
        assert pg.input_value("#input") == "a reply not sent"
        assert pg.errors == [], pg.errors
        b.close()


def test_a_running_chat_goes_on_and_attached_files_are_asked_about(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.fill("#input", "check the website")                     # the mock model asks to use the internet: the chat waits
        pg.click("#sendBtn")
        pg.wait_for_selector(".appr", timeout=60000)
        sid = pg.evaluate("S.cur.id")
        pg.evaluate("() => { S.attachments = [{name: 'a.txt', data: 'eA==', size: 1}]; renderAttach(); }")
        pg.evaluate("() => { window.stay = 1; openSettings('appearance'); }")
        pg.select_option("#apLang", "ar")
        pg.click(".dlg-scrim .btn:not(.primary):not(.danger)")     # Cancel: nothing changes, the choice goes back
        pg.wait_for_function("() => $('#apLang').value === 'en'")
        assert pg.evaluate("() => [window.stay, S.attachments.length]") == [1, 1]
        pg.evaluate("() => { S.attachments = []; renderAttach(); }")
        pg.select_option("#apLang", "ar")
        _reloaded(pg, "ar")
        pg.wait_for_function("id => S.cur && S.cur.id === id", arg=sid)
        pg.wait_for_selector(".appr:not(.done) button", state="attached")
        assert pg.evaluate("S.cur.view.state") == "waiting"
        b.close()


def test_the_sign_in_screen_offers_both_languages(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.evaluate("() => { store('onbFull', 1); showOnboarding(); }")
        assert pg.evaluate("() => $$('#onb .onb-lang button').map(b => [b.textContent, b.lang, b.getAttribute('aria-pressed')])") == \
            [["English", "en", "true"], ["العربية", "ar", "false"]]
        pg.click("#onb .onb-lang [lang=ar]")
        _reloaded(pg, "ar")
        assert _lang(pg) == ["ar", "rtl"]
        b.close()


def test_a_project_page_comes_back_with_its_draft(app):
    """Changing the language on a project's page opened an empty new chat instead."""
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pid = pg.evaluate("async () => { const r = await post('/api/pj', {name: 'Alpha'}); await loadPj(); return S.pj[0].id; }")
        pg.evaluate("p => openProject(p)", pid)
        pg.fill("#input", "for this project")
        pg.evaluate("() => openSettings('appearance')")
        pg.select_option("#apLang", "ar")
        _reloaded(pg, "ar")
        pg.wait_for_selector("#apLang")
        assert pg.evaluate("() => [S.view, S.pjId, $('#input').value]") == ["project", pid, "for this project"]
        assert pg.errors == [], pg.errors
        b.close()
