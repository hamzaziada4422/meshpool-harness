"""The whole default path at 1280x800 as a banker meets it: first run, an example button, a question, deck building, the
result, a revision and an error. A real app and the mock model; the engine's events are replayed (no model is called).
The bar: one plain question at a time with buttons, no jargon, no paths, no check names. Ports 9022 and 9023.
Screenshots go to the f1 folder (F1_SHOTS)."""
from __future__ import annotations

import base64
import re

import pytest

from f1_support import App, new_page, shot, sync_api

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
JARGON = re.compile(r"/tmp/|/Users/|/home/|\\\\|\.json|\.run\b|MH_|LibreOffice|soffice|\bMCP\b|mcp__|make_deck|revise_slides|"
                    r"\bforge\b|\brule[s]? (failing|passed)|\btokens?\b|\bcontext window\b|\beffort\b|\bharness\b|"
                    r"\bengine\b|127\.0\.0\.1|localhost|\bAPI\b|Traceback|\bundefined\b|\bnull\b", re.I)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("f1audit"), 9022, 9023)
    yield a
    a.stop()


def _clean(pg, where, sel="body"):
    txt = pg.inner_text(sel)
    bad = JARGON.findall(txt)
    assert not bad, (where, bad, txt[:1500])


def test_the_default_path_reads_plainly_from_first_run_to_a_revision(app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        pg.evaluate("() => { localStorage.removeItem('mp_dev'); }")
        # 1. first run: four example buttons, nothing about models, folders or templates to decide
        pg.wait_for_timeout(1200)
        shot(pg, "audit-1-first-run")
        _clean(pg, "first run")
        starters = pg.eval_on_selector_all(".starters button", "els => els.map(e => e.textContent)")
        assert len(starters) == 3, starters               # a first launch: three starters on bundled sample files
        # after the first launch: four example buttons (polish 2026-12, test_firstrun*)
        pg.evaluate("() => store('firstrun_done', true)")
        pg.click("#newThread")
        pg.wait_for_selector(".starters button[data-s*='pitch deck']", timeout=10000)
        starters = pg.eval_on_selector_all(".starters button", "els => els.map(e => e.textContent)")
        assert sum(1 for s in starters if "deck" in s or "Excel" in s or "DCF" in s or "Summarize" in s) == 4, starters
        assert "Auto" not in pg.inner_text("#selrow"), pg.inner_text("#selrow")
        # 2. an example button fills the message box and waits for Send
        pg.click(".starters button[data-s*='pitch deck']")
        assert "pitch deck" in pg.input_value("#input")
        shot(pg, "audit-2-example")
        # 3. a chat: the user's message, then two questions that must come one at a time, with buttons
        pg.evaluate("""() => { openThread('t-audit', true); if (S.cur.pollT) { clearTimeout(S.cur.pollT); clearInterval(S.cur.pollT); }
            S.cur.pollT = null; stopStream(S.cur); S.cur.stage = null; $('#col').replaceChildren(); $('#col').classList.remove('loading');
            S.cur.ready = true; S.cur.view = Object.assign({}, S.cur.view, {workdir: '/w'});
            [{type: 'user', text: 'Make a pitch deck from these files', i: 0},
             {type: 'question', id: 'q1', i: 1, timeout_s: 600, questions: [
               {question: 'Who is the deck for?', header: 'Audience', options: [{label: 'The investment committee', recommended: true}, {label: 'A client'}]},
               {question: 'How long should it be?', header: 'Length', options: [{label: 'About 6 slides', recommended: true}, {label: 'About 12 slides'}]}]}].forEach(applyEv); }""")
        pg.wait_for_timeout(400)
        shot(pg, "audit-3-questions")
        _clean(pg, "questions", "#col")
        visible_q = pg.evaluate("() => [...document.querySelectorAll('#col .qcard .qq')].filter(e => e.offsetParent !== null).length")
        assert visible_q == 1, f"{visible_q} questions on screen at once"
        # answering the first one moves to the second; the last answer sends
        pg.click("#col .qcard .qq:not([hidden]) .qopt[data-l]")
        pg.wait_for_timeout(300)
        shot(pg, "audit-3b-second-question")
        assert "How long" in pg.inner_text("#col .qcard")
        # 4. building: one calm card, plain stages
        pg.evaluate("""() => { document.querySelector('#col .qcard')?.remove();
            [{type: 'assistant', text: 'I will build the deck now.', i: 2},
             {type: 'tool_start', id: 'tk1', name: 'mcp__meshpool-office__make_deck', mcp: true, i: 3, input: {request: 'deck', files: ['a.xlsx']}},
             {type: 'job_stage', text: 'Deck: writing 6 slides'}].forEach(applyEv); }""")
        pg.wait_for_timeout(300)
        shot(pg, "audit-4-building")
        _clean(pg, "building", "#col")
        # 5. the result: a short reply and the result card; no paths, no check names
        pg.route("**/api/deck-preview*", lambda route, req: route.fulfill(status=200, content_type="image/png", body=PNG))
        pg.evaluate("""() => { document.querySelector('#col .deckprog010')?.remove();
            [{type: 'tool_end', id: 'tk1', ok: true, i: 4},
             {type: 'assistant', text: 'Your 6 slide deck for the investment committee is ready. I checked the numbers against your files.', i: 5},
             {type: 'turn_end', i: 6},
             {type: 'deck_preview', deck: 'Acme lending.pptx', path: '/w/Acme lending.pptx', rel: 'Acme lending.pptx', slides: 6, i: 7,
              images: [1, 2, 3, 4, 5, 6].map(i => 'job/preview/slide_0' + i + '.png'),
              checks: 'Checked the slide layout and text, and that the file opens cleanly.', not_checked: [], failed: 0, details: [], alternatives: {}}].forEach(applyEv); }""")
        pg.wait_for_timeout(500)
        shot(pg, "audit-5-result")
        _clean(pg, "result", "#col")
        # 6. a revision: the same file, said in one line
        pg.evaluate("""() => { [{type: 'user', text: 'Make the title shorter', i: 8},
             {type: 'assistant', text: 'Done. The title now fits on one line.', i: 9}, {type: 'turn_end', i: 10},
             {type: 'deck_preview', deck: 'Acme lending.pptx', path: '/w/Acme lending.pptx', rel: 'Acme lending.pptx', slides: 6, i: 11,
              images: [1, 2, 3].map(i => 'job/preview/slide_0' + i + '.png'),
              checks: 'Checked the slide layout and text, and that the file opens cleanly.', not_checked: [], failed: 0, details: [], alternatives: {}}].forEach(applyEv); }""")
        pg.wait_for_timeout(500)
        shot(pg, "audit-6-revision")
        _clean(pg, "revision", "#col")
        assert "(2)" not in pg.inner_text("#col")
        # 7. an error: what happened and what to do, with a button
        pg.evaluate("""() => { applyEv({type: 'error', text: "Can't reach the model service. It did not answer for 3 min, so meshpool stopped waiting. Press Try again, or check the connection in Settings.", again: true, settings: true, host: '127.0.0.1:9', i: 12}); }""")
        pg.wait_for_timeout(400)
        shot(pg, "audit-7-error")
        _clean(pg, "error", "#col")
        assert pg.locator("#col button", has_text="Try again").count() >= 1
        assert pg.errors == [], pg.errors
        b.close()
