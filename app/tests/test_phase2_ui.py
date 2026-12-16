"""Phase 2 in the app (Chromium, the real page; no model is called):
- item 4: a turn that made a deck shows its slides under the reply, with the checks that ran and what was not checked;
- item 5: with no slide library, Chat shows one hint to add templates in Settings, Slide library; it can be dismissed,
  and the deck starter gives the hint once.
Skipped when no Chromium can start here."""
from __future__ import annotations

import base64

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _fake_chat, _launch, app, page  # noqa: E402,F401  (fixtures: the app, a page on it)

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def test_a_deck_turn_shows_its_slides_and_its_checks(page):  # noqa: F811
    _fake_chat(page)
    asked = []
    page.route("**/api/deck-preview*", lambda route, req: (asked.append(req.url), route.fulfill(
        status=200, content_type="image/png", body=PNG)))
    got = page.evaluate("""async () => {
        [{type: 'user', text: 'Make a slide that shows the TAM, SAM, and SOM', i: 0},
         {type: 'assistant', text: 'Built egypt.pptx: one slide.', i: 1},
         {type: 'turn_end', i: 2},
         {type: 'deck_preview', deck: 'egypt.pptx', slides: 1, i: 3,
          images: ['20261130-1-slides-a/preview/slide_01.png'],
          checks: 'Checked the deck. Not checked: how the slides look when drawn (LibreOffice did not start).',
          not_checked: ['how the slides look when drawn (LibreOffice did not start)']}].forEach(applyEv);
        await new Promise(r => setTimeout(r, 400));
        const box = document.querySelector('#col .deckres010');
        const img = box?.querySelector('img');
        return {head: box?.querySelector('.dr-ttl')?.innerText, n: box?.querySelectorAll('.dr-th img').length,
                src: img?.getAttribute('src') || '', loaded: img ? img.naturalWidth : 0,
                chk: box?.querySelector('.dr-chk')?.textContent || '', det: box?.querySelector('.dr-det p')?.textContent || '',
                after: !!box?.closest('.after010')}; }""")
    assert got["head"].replace("\n", " ") == "egypt 1 slide", got
    assert got["n"] == 1 and got["loaded"] == 1 and got["after"], got
    assert "/api/deck-preview?chat=" in got["src"] and "slide_01.png" in got["src"] and "&t=" in got["src"], got
    assert got["chk"] == "Checked, except how the slides look on screen.", got      # said plainly, once, no reasons or settings
    assert got["det"].startswith("Checked the deck. Not checked: how the slides look"), "the full line is under Details"
    assert asked, "the picture is fetched from the chat's preview route"
    assert page.errors == [], page.errors


def test_no_preview_and_no_checks_are_said_plainly(page):  # noqa: F811
    _fake_chat(page, "t-pv2")
    got = page.evaluate("""() => {
        [{type: 'user', text: 'fix the funnel', i: 0}, {type: 'assistant', text: 'Rebuilt slide 1.', i: 1},
         {type: 'turn_end', i: 2},
         {type: 'deck_preview', deck: 'egypt.pptx', slides: 1, images: [], why: 'LibreOffice could not draw the slides',
          checks: '', not_checked: [], i: 3}].forEach(applyEv);
        const box = document.querySelector('#col .deckres010');
        return [box.querySelector('.dr-note').textContent, box.querySelector('.dr-chk').textContent]; }""")
    assert got == ["Pictures of the slides could not be made here. The deck itself is saved.",
                   "No checks ran on this deck."], got
    assert page.errors == [], page.errors


def test_no_library_hint_on_the_home_page_once_and_dismissible(page):  # noqa: F811
    page.route("**/api/slide-library", lambda route, req: route.fulfill(
        status=200, content_type="application/json",
        body='{"library": {"exists": false, "slides": 0, "templates": 0, "files": 0}, "job": {"state": "idle"}}'))
    got = page.evaluate("""async () => {
        await S.libP;      // the page's own first ask (the real server, before the route above) lands before the reset
        localStorage.removeItem('mp_cards_off'); localStorage.removeItem('mp_slidelib_hint'); store('firstrun_done', true);
        S.libEmpty = undefined; S.mode = 'chat'; S.cur = null; S.view = 'chat'; S.threads = [{id: 'c1', title: 'First chat'}]; renderHero();
        await new Promise(r => setTimeout(r, 500));
        const card = document.querySelector('.setupcard[data-card="slidelib"]');
        const text = card ? card.textContent : '';
        let opened = ''; const real = window.openSettings; openSettings = s => { opened = s; };
        deckStarterHint('Make a deck'); await new Promise(r => setTimeout(r, 100));
        const toasts1 = [...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ');
        deckStarterHint('Make a deck'); await new Promise(r => setTimeout(r, 100));
        const hinted = document.querySelectorAll('.toast').length;
        card.querySelector('#cardGo').click();
        openSettings = real;
        renderHero(); await new Promise(r => setTimeout(r, 100));
        return {text, opened, toasts1, hinted, gone: !document.querySelector('.setupcard[data-card="slidelib"]')}; }""")
    assert "Add your slide templates in Settings, Slide library." in got["text"], got
    assert got["toasts1"] == "", got      # qa1-014: the card says it; no toast over the first message
    assert got["opened"] == "library" and got["gone"] and got["hinted"] <= 1, got
    assert page.errors == [], page.errors


def test_no_hint_when_the_library_has_slides(page):  # noqa: F811
    page.route("**/api/slide-library", lambda route, req: route.fulfill(
        status=200, content_type="application/json",
        body='{"library": {"exists": true, "slides": 42, "templates": 3, "files": 5}, "job": {"state": "idle"}}'))
    got = page.evaluate("""async () => {
        localStorage.removeItem('mp_cards_off'); S.libEmpty = undefined; S.mode = 'chat'; S.cur = null; renderHero();
        await new Promise(r => setTimeout(r, 500)); renderHero();
        return !!document.querySelector('.setupcard[data-card="slidelib"]'); }""")
    assert got is False


def test_with_the_built_in_library_the_hint_invites_own_templates_not_a_first_library(page):  # noqa: F811
    page.route("**/api/slide-library", lambda route, req: route.fulfill(
        status=200, content_type="application/json",
        body='{"library": {"exists": false, "slides": 0, "templates": 0, "files": 0, "builtin": {"slides": 489, '
             '"templates": 62, "icons": 299, "charts": 69}}, "job": {"state": "idle"}, "sources": []}'))
    got = page.evaluate("""async () => {
        await S.libP;      // the page's own first ask (the real server, before the route above) lands before the reset
        localStorage.removeItem('mp_cards_off'); localStorage.removeItem('mp_slidelib_hint'); store('firstrun_done', true);
        S.libEmpty = undefined; S.libBuiltin = undefined; S.mode = 'chat'; S.cur = null; S.view = 'chat'; S.threads = [{id: 'c1', title: 'First chat'}]; renderHero();
        await new Promise(r => setTimeout(r, 500));
        const card = document.querySelector('.setupcard[data-card="slidelib"]');
        const text = card ? card.textContent : '';
        deckStarterHint('Make a deck'); await new Promise(r => setTimeout(r, 100));
        const toasts = [...document.querySelectorAll('.toast')].map(t => t.textContent).join(' | ');
        return {text, toasts}; }""")
    assert "meshpool comes with a slide library. Add your own templates" in got["text"], got
    assert got["toasts"] == "", got       # qa1-014: no toast over the first message
    assert "Add your slide templates in Settings, Slide library." not in got["text"], got
    assert page.errors == [], page.errors


def test_settings_shows_the_built_in_library_and_your_additions(page):  # noqa: F811
    page.route("**/api/slide-library", lambda route, req: route.fulfill(
        status=200, content_type="application/json",
        body='{"library": {"exists": true, "own": true, "env": false, "path": "/d/slide-library", "slides": 4, '
             '"templates": 1, "files": 2, "icons": 2, "charts": 2, "builtin": {"slides": 489, "templates": 62, '
             '"icons": 299, "charts": 69}}, "job": {"state": "idle"}, "picker": false, "sources": []}'))
    got = page.evaluate("""async () => {
        openSettings('library'); await new Promise(r => setTimeout(r, 600));
        const built = document.querySelector('#libBuilt');
        return {built: built?.textContent || '', hidden: built?.hidden, mine: document.querySelector('#libCard')?.textContent || '',
                del: document.querySelector('#libDel')?.hidden, delText: document.querySelector('#libDel')?.textContent || ''}; }""")
    assert got["hidden"] is False and "489" in got["built"] and "62" in got["built"] and "think-cell" in got["built"], got
    assert "Added by you" in got["mine"] and got["del"] is False, got
    assert "The built-in library stays" in got["delText"], got
    assert page.errors == [], page.errors
