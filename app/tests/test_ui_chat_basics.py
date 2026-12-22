"""Chat basics in the real app in Chromium: the message box says in plain words what its buttons and chips do, a chat in
a pinned project is listed once, and @ finds the files of the project folder before the first message is sent."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_audit023 import app, page  # noqa: E402,F401  (the fixtures)


def test_the_composer_buttons_and_chips_use_plain_words(page):
    # Polish 2026-12: Work's composer is +, send and the model chip; Incognito shows while on; access is on Code's.
    page.evaluate("() => { S.mode = 'chat'; syncMode?.(); newThread(); S.draft.incognito = true; renderBar(); }")
    got = page.evaluate("""() => Object.fromEntries(['#attBtn', '#incogBtn', '#mPill'].map(s => {
        const b = document.querySelector(s); return [s, b ? [b.getAttribute('aria-label') || '', b.dataset.tip || '', b.textContent.trim()] : null]; }))""")
    for sel, row in got.items():
        assert row and row[0] and row[1], (sel, row)                      # a tooltip and an accessible name on each
    assert "Incognito" in got["#incogBtn"][1] and "files" in got["#attBtn"][1]
    page.evaluate("() => { S.draft.incognito = false; S.mode = 'code'; syncMode?.(); newThread(); }")
    page.wait_for_selector("#aPill")
    assert page.evaluate("() => document.querySelector('#aPill').textContent.trim()") == "Asks before risky steps"
    for mode, word in (("edits", "Edits files freely"), ("auto", "Works on its own"), ("ask", "Asks before risky steps")):
        page.evaluate("m => { setMode(m); renderBar(); }", mode)
        assert page.evaluate("() => document.querySelector('#aPill').textContent.trim()") == word
    page.click("#aPill")
    page.wait_for_selector("#ctx .mi")
    text = page.inner_text("#ctx")
    assert not any(w in text.lower() for w in ("sandbox", "git ", "commit")), text
    page.keyboard.press("Escape")


def test_the_model_chip_says_auto_while_auto_is_chosen(page):
    page.evaluate("""() => { S.models = Object.assign({}, S.models || {}, {models: [{id: 'm-one', name: 'Model One'}, {id: 'm-two', name: 'Model Two'}], default: 'm-one'});
        S.mode = 'chat'; syncMode?.(); newThread(); S.draft.harness = 'meshpool-auto'; S.draft.effort = ''; S.draft.model = ''; renderBar(); }""")
    got = page.evaluate("""() => { const auto = modelIsAuto(), c = document.querySelector('#mPill');
        return {auto, chip: c.querySelector('.lbl').textContent, tip: c.dataset.tip, eff: !!c.querySelector('em')}; }""")
    # 0.0.30: the chip names the model; "recommended" is only a small tag next to it (chat for non-developers: no "Auto")
    assert got["auto"] and got["chip"] == "M One" and got["eff"], got
    assert page.evaluate("() => document.querySelector('#mPill em.rectag').textContent") == "recommended"
    assert "M One" in got["tip"] and "recommended" in got["tip"], got
    page.evaluate("() => { S.draft.model = 'm-two'; renderBar(); }")
    page.wait_for_timeout(300)
    chip = page.evaluate("() => document.querySelector('#mPill .lbl').textContent")
    assert chip.endswith("Two"), chip                      # the chosen model's own name, not "Auto"


def test_a_chat_in_a_pinned_project_is_listed_once(page):
    page.evaluate("""() => { S.mode = 'chat'; S.pj = [{id: 'p_aaaaaaaaaa', name: 'Bakery', pinned: true, updated: 3}];
        S.pjOpen = new Set(['p_aaaaaaaaaa']);
        S.threads = [{id: 't1', title: 'Bread prices', project_id: 'p_aaaaaaaaaa', updated: 5, pinned: false},
                     {id: 't2', title: 'Pinned in project', project_id: 'p_aaaaaaaaaa', updated: 4, pinned: true},
                     {id: 't3', title: 'Loose chat', project_id: '', updated: 2}];
        renderSide(); }""")
    rows = page.evaluate("() => [...document.querySelectorAll('#sideList li.th[data-id]')].map(x => x.dataset.id)")
    assert sorted(rows) == ["t1", "t2", "t3"], rows                       # each once
    recents = page.evaluate("""() => [...document.querySelectorAll('#sideList ul.threads:not(.prj):not(.sub) > li.th')].map(x => x.dataset.id)""")
    assert recents == ["t3"], recents


def test_at_finds_the_files_of_the_project_folder_in_a_new_chat(page, app):
    from pathlib import Path
    work = Path(app["work"])
    (work / "company_list.xlsx").write_text("x")
    (work / "comparison.txt").write_text("x")
    page.evaluate("""async w => { S.mode = 'chat'; const r = await post('/api/pj', {name: 'Deals', link: {type: 'folder', path: w}});
        await loadPj(); newThread(); S.draft.project = ''; S.draft.pid = r.id || r.project.id; renderBar(); }""", str(work))
    page.click("#input")
    page.keyboard.type("see @comp")
    page.wait_for_selector("#pop", timeout=5000)
    text = page.inner_text("#pop")
    assert "comparison.txt" in text and "company_list.xlsx" in text, text
