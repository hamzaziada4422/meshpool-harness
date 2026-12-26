"""Audit 0.0.21, chat page: the outage line names the endpoint and offers Retry now, Stop and Open Settings (B5).
Drives the real app in Chromium like test_sr_ui.py; no model is called. Skipped when no Chromium can start here."""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _fake_chat, _launch, app, page  # noqa: E402,F401  (fixtures: the app, a page on it)


def test_outage_line_names_the_host_and_offers_retry_stop_and_settings(page):  # noqa: F811
    _fake_chat(page)
    calls = []
    page.route("**/api/agent/*/probe", lambda route, req: (calls.append(req.url), route.fulfill(
        status=200, content_type="application/json", body="{}")))
    got = page.evaluate("""async () => {
        applyEv({type: 'user', text: 'hello', i: 0});
        applyEv({type: 'status', down: true, attempt: 1, i: 1, host: 'llm.meshpool.ai',
                 text: "The model endpoint isn't answering (nothing answered at that address). Checking again in 20 s, attempt 2, for up to 3 min. Press Stop to end."});
        const line = [...document.querySelectorAll('#col .note')].find(x => /Can't reach/.test(x.textContent));
        const text = line?.querySelector('.dn')?.textContent;
        const buttons = [...(line?.querySelectorAll('button') || [])].map(b => b.textContent);
        line.querySelector('[data-dretry]').click();
        await new Promise(r => setTimeout(r, 50));
        const afterRetry = line.querySelector('.dn').textContent;
        let opened = '';
        const realOpen = window.openSettings; openSettings = s => { opened = s; };
        line.querySelector('[data-dset]').click();
        openSettings = realOpen;
        applyEv({type: 'status', down: false, i: 2, host: 'llm.meshpool.ai', text: 'The model endpoint is answering again. Picking up where it left off.'});
        return {text, buttons, afterRetry, opened, back: line.querySelector('.dn').textContent,
                left: line.querySelectorAll('button').length}; }""")
    assert got["text"] == "Can't reach llm.meshpool.ai. Check your internet connection. Trying again in 20 s.", got
    assert got["buttons"] == ["Retry now", "Stop", "Open Settings"], got
    assert any(c.endswith("/probe") for c in calls) and got["afterRetry"].endswith("Checking now."), (calls, got)
    assert got["opened"] == "general", got
    assert got["back"].startswith("llm.meshpool.ai is answering again") and got["left"] == 0, got
    assert page.errors == [], page.errors


def test_outage_error_offers_try_again_and_settings(page):  # noqa: F811
    _fake_chat(page)
    got = page.evaluate("""() => {
        applyEv({type: 'user', text: 'hello', i: 0});
        applyEv({type: 'error', i: 1, again: true, settings: true, host: 'llm.meshpool.ai',
                 text: "Can't reach llm.meshpool.ai. It did not answer for 3 min. Try again, or switch to another provider in Settings."});
        const n = [...document.querySelectorAll('#col .note.bad')].pop();
        return [...n.querySelectorAll('button')].map(b => b.textContent); }""")
    assert got == ["Try again", "Open Settings"], got
    assert page.errors == [], page.errors


def test_all_steps_failed_puts_a_warning_on_the_answer_and_opens_the_steps(page):  # noqa: F811
    """B9: "I created hello.py and ran it" under a collapsed "2 steps, 2 had a problem" read as success."""
    _fake_chat(page)
    got = page.evaluate("""() => {
        S.steps = false;
        [{type: 'user', text: 'make hello.py and run it', i: 0},
         {type: 'tool_start', id: 'a', name: 'write', summary: 'hello.py', i: 1},
         {type: 'tool_end', id: 'a', ok: false, output: "ERROR: unknown tool 'write'", i: 2},
         {type: 'tool_start', id: 'b', name: 'bash', summary: 'python hello.py', i: 3},
         {type: 'tool_end', id: 'b', ok: false, output: "ERROR: unknown tool 'bash'", i: 4},
         {type: 'assistant', text: 'I created hello.py and ran it.', i: 5},
         {type: 'turn_end', i: 6},
         {type: 'steps_failed', n: 2, text: 'None of the steps worked', why: 'There is no tool with that name.', i: 7},
         {type: 'checks_line', warn: true, text: 'Checked · none of the steps worked', summary: 'x', items: [], i: 8}].forEach(applyEv);
        const g = document.querySelector('#col .work'), ai = document.querySelector('#col .msg-ai');
        const w = ai.previousElementSibling;
        return {open: g.open, label: g.querySelector('.wl').textContent,
                warn: w && w.classList.contains('stepwarn') ? w.textContent : '', icon: !!(w && w.querySelector('svg')),
                chk: document.querySelector('.chkline.warn summary')?.textContent || ''}; }""")
    assert got["open"] is True, got
    assert got["label"] == "2 steps", got                       # U2 (0.0.23 audit): the warning says it, once
    assert got["warn"] == "None of the steps workedThere is no tool with that name." and got["icon"], got      # and why (UXFAIL 2)
    assert got["chk"] == "", got                                # a 0.0.23 chat's extra line is not drawn again
    assert page.errors == [], page.errors
