"""Web UI fixes from the finance and first-time user persona runs (SR ids). Each test drives the real app (python -m
meshpool_harness ui) in Chromium, as test_ui_bugs018.py does. No model is called. Skipped when no Chromium can start
here (outside CI)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_sr_sheet_preview import budget  # noqa: E402
from test_ui_bugs018 import _fake_chat, _launch, app, page  # noqa: E402,F401  (fixtures: the app, a page on it)

INIT = ("try { localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_permsAsked', '1'); "
        "localStorage.removeItem('mp_last_chat'); } catch (e) {}")


def _home(app) -> Path:  # noqa: F811
    return Path(app["work"]).parent / "mh"            # the app's own data folder: a root the preview may read


# ---------------------------------------------------------------------------------------------------- SR-02 to SR-04
@pytest.mark.parametrize("width", [1024, 1366])
def test_sheet_preview_fits_and_shows_values_as_formatted(app, width):  # noqa: F811
    """SR-02..04, at the two widths the tester used: every column of the budget is in view (only Q1 was), numbers
    have their format, a total shows its value with the formula on hover, and the hidden sheet says so."""
    budget(_home(app) / "Budget_sr.xlsx", cached={"B6": 466000, "C6": 472500, "D6": 487000, "E6": 1425500})
    with sync_api.sync_playwright() as pw:
        b = _launch(pw)
        pg = b.new_page(viewport={"width": width, "height": 760})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script(INIT)
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.evaluate("r => openPreview(r, 'Budget_sr.xlsx')", str(_home(app)))
        pg.wait_for_selector(".pv-sheet table tbody tr")
        got = pg.evaluate("""() => {
            const w = document.querySelector('.pv-sheet'), box = w.getBoundingClientRect();
            const heads = [...w.querySelectorAll('thead th')].slice(1);
            const rows = [...w.querySelectorAll('tbody tr')].map(tr => [...tr.querySelectorAll('td')]);
            const total = rows.find(r => r[0] && r[0].textContent === 'Total');
            return {inView: heads.map(h => h.getBoundingClientRect().right <= box.right + 1),
                    salaries: rows.find(r => r[0] && r[0].textContent === 'Salaries').map(td => td.textContent),
                    total: total.map(td => td.textContent), totalTip: total[1].title,
                    cut: [...w.querySelectorAll('td:not(.spill)')].filter(td => td.scrollWidth > td.clientWidth).map(td => td.textContent),
                    title: (e => [e.textContent, e.scrollWidth <= e.clientWidth])(w.querySelector('.spill > span')),
                    tabs: [...document.querySelectorAll('#pvTabs button')].map(t => t.textContent)};
        }""")
        b.close()
    assert got["inView"] == [True] * 5, got
    assert got["cut"] == [], got                                # 0.0.52: "1,261,..." is not a number anyone can use, and "Budget y..." had room
    assert got["title"] == ["Northwind Ltd - 2026 operating budget (actuals)", True], got     # it runs on over the empty cells
    assert got["salaries"][1:4] == ["412,000", "418,500", "431,200"], got
    assert got["total"][1] == "466,000" and got["totalTip"] == "=SUM(B4:B5)", got
    assert got["tabs"] == ["Budget", "Assumptions (hidden)"], got
    assert errors == [], errors


# ---------------------------------------------------------------------------------------------------- SR-07
LINE = "\n\nAttached files (in this chat's folder): Budget_2026.xlsx"


def test_message_put_back_by_undo_has_no_internal_line_and_keeps_its_files(page):  # noqa: F811
    """SR-07: Undo put "Attached files (in this chat's folder): ..." in the message box, and a second Undo ran two
    messages together. The line is gone, the file is a chip, a second fill replaces the first, and the file is named
    again (in the same words) when the message is sent."""
    _fake_chat(page)
    sent = []
    page.route(re.compile(r".*/api/agent/t-ui018/send$"),
               lambda r: (sent.append(json.loads(r.request.post_data or "{}")), r.fulfill(json=({"sent": {}})))[1])
    got = page.evaluate("""t => { const i = $('#input'); i.value = '';
        fillInput('Please turn the deck into a PDF.');
        fillInput('The Total row looks wrong. Please fix it.' + t);
        return {box: i.value, chips: [...document.querySelectorAll('#attachRow .att-chip')].map(c => c.textContent.replace('×', '').trim())}; }""",
                        LINE)
    assert got == {"box": "The Total row looks wrong. Please fix it.", "chips": ["Budget_2026.xlsx"]}, got
    page.evaluate("() => sendNow(false)")
    page.wait_for_timeout(500)
    assert sent and sent[0]["text"] == "The Total row looks wrong. Please fix it." + LINE, sent
    assert sent[0]["files"] == [], sent
    kept = page.evaluate("""() => { const i = $('#input'); i.value = 'my own draft'; fillInput('An older message'); return i.value; }""")
    assert kept == "my own draft\n\nAn older message"                 # what the user typed is never replaced
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------- SR-12
def test_user_bubble_shows_attachments_as_chips(page):  # noqa: F811
    """SR-12: the chat showed the internal line under the user's message. It shows the file as a chip instead."""
    _fake_chat(page)
    got = page.evaluate("""t => { applyEv({type: 'user', text: 'What is on this invoice?' + t, i: 0});
        const b = document.querySelector('#col .msg-user .b');
        return {text: b.textContent, chips: [...b.querySelectorAll('.att .flink')].map(x => [x.textContent, x.dataset.open]),
                copy: userText(b.closest('.msg-user'))}; }""", LINE.replace("Budget_2026.xlsx", "Invoice March.pdf"))
    assert "Attached files" not in got["text"] and got["text"].startswith("What is on this invoice?"), got
    assert got["chips"] == [["Invoice March.pdf", "Invoice March.pdf"]], got
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------- SR-11
def test_model_service_down_is_one_line_and_the_status_says_so(page):  # noqa: F811
    """SR-11: every check while the service was down added a line (7 for one outage) and the status said Thinking."""
    _fake_chat(page)
    got = page.evaluate("""() => { applyEv({type: 'user', text: 'a nice winter flower?', i: 0});
        for (let n = 1; n <= 3; n++) applyEv({type: 'status', down: true, attempt: n, i: n,
            text: `The model endpoint isn't answering (nothing answered at that address). Checking again in ${n * 10} s, attempt ${n + 1}, for up to 30 min. Press Stop to end.`});
        const notes = [...document.querySelectorAll('#col .note')].filter(x => /not answering/.test(x.textContent));
        const last = notes[0]?.textContent;
        S.cur.working = true; S.cur.since = Date.now(); S.cur.view = Object.assign(S.cur.view || {}, {state: 'working'}); workTick(S.cur);
        const status = document.querySelector('#working .wt')?.textContent;
        applyEv({type: 'status', down: false, i: 9, text: 'The model endpoint is answering again. Picking up where it left off.'});
        workTick(S.cur);
        return {n: notes.length, last, status, after: document.querySelector('#working .wt')?.textContent,
                back: [...document.querySelectorAll('#col .note')].filter(x => /answering again/.test(x.textContent)).length,
                down: [...document.querySelectorAll('#col .note')].filter(x => /not answering/.test(x.textContent)).length}; }""")
    assert got["n"] == 1 and "Trying again in 30 s" in got["last"] and "attempt" not in got["last"], got   # plain words since the persona pass (test_ui_persona019)
    assert got["status"] == "Waiting for the model service", got
    assert got["after"] != "Waiting for the model service" and got["back"] == 1 and got["down"] == 0, got   # the same line
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------- SR-10
def test_setup_and_model_picker_offer_the_meshpool_key_only(app):  # noqa: F811
    """Decision of 3 Dec 2026, widened by the polish brief of 6 Dec 2026: with the sign-ins off (the default), onboarding
    offers the meshpool key or the user's own OpenAI-compatible key, never the ChatGPT sign-in, and the model picker has
    no ChatGPT tab, even when the agent list says Codex could sign in."""
    with sync_api.sync_playwright() as pw:
        b = _launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        pg.add_init_script("try { localStorage.setItem('mp_permsAsked', '1'); } catch (e) {}")
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        assert pg.evaluate("() => [S.settings.signins, S.settings.chatgpt_shown]") == [False, False]
        pg.evaluate("() => showOnboarding()")
        pg.wait_for_selector("#oMpSign")
        assert pg.eval_on_selector_all("[data-prov]", "xs => xs.length") == 0          # 0.0.47: sign in, nothing to pick
        assert "Sign in to meshpool" in pg.inner_text("#onbKey h1")
        assert "Sign up at meshpool.ai" in pg.inner_text("#oCredit")
        pg.evaluate("() => { $('#onb').remove(); modelPop($('#mPill')); }")
        pg.wait_for_selector("#ml")
        assert pg.eval_on_selector_all("#mtabs [data-tab]", "xs => xs.length") == 0
        assert "ChatGPT" not in pg.inner_text("#ml")
        b.close()


def test_onboarding_offers_no_chatgpt_sign_in_even_when_sign_ins_are_on(app):  # noqa: F811
    """SR-10 was a ChatGPT sign-in in onboarding that kept running after another option was picked. 0.0.47: onboarding
    has only Sign in with meshpool, also when the sign-ins are switched on, so there is nothing to keep running."""
    with sync_api.sync_playwright() as pw:
        b = _launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        pg.add_init_script("try { localStorage.setItem('mp_permsAsked', '1'); } catch (e) {}")

        def signins_on(route):
            r = route.fetch()
            route.fulfill(response=r, json=dict(r.json(), signins=True, chatgpt_shown=True))
        pg.route(re.compile(r".*/api/settings$"), signins_on)
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.evaluate("() => showOnboarding()")
        pg.wait_for_selector("#oMpSign")
        assert pg.locator("[data-prov=chatgpt]").count() == 0 and pg.locator("#oSign").count() == 0
        assert "ChatGPT" not in pg.inner_text("#onbKey")
        b.close()


# ---------------------------------------------------------------------------------------------------- SR-13
def test_billing_text_matches_the_provider(page):  # noqa: F811
    """SR-13: Plan and billing said "A Meshpool key is saved on this computer" to someone on another provider."""
    # M34: the text follows the host in use, not a provider label. 0.0.47: it speaks of signing in, never of a key.
    got = page.evaluate("""() => { const s0 = S.settings; const out = {};
        for (const [k, host, set] of [['other', 'https://api.openai.com/v1', true], ['in', 'https://llm.meshpool.ai/v1', true], ['out', '', false]]) {
          S.settings = Object.assign({}, s0, {fields: [{key: 'MESHPOOL_BASE_URL', value: host}]});
          out[k] = billingText({set}); }
        S.settings = s0; return out; }""")
    assert "api.openai.com" in got["other"], got
    assert got["in"].startswith("You are signed in to meshpool"), got
    assert got["out"].startswith("You are not signed in to meshpool"), got
    assert not any("key" in v.lower() for v in got.values()), got
    assert page.errors == [], page.errors
