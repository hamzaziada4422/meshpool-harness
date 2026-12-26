"""Three old faults of the screen (docs/plan/finance/ux/old_faults.md): the icons stood between the answer and its file, the
model button named a model while its menu ticked Automatic, and the permissions a person had saved were folded away."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401  (the real app and a browser page)


def test_a_file_card_stands_between_the_answer_and_its_icons(page):  # noqa: F811
    _fake_chat(page, "t-order", view={"workdir": page.app["work"]})
    got = page.evaluate("""() => { const cur = S.cur, seen = [];
        for (const t of [1, 2]) {
          applyEv({type: 'user', text: 'Make the letter', i: t * 10});
          cur.view.turns = [...(cur.view.turns || []), {n: t, changed: [{path: `Letter ${t}.docx`, status: 'added'}]}];
          for (const e of [{type: 'assistant', text: 'Done.', i: t * 10 + 1}, {type: 'turn_end', i: t * 10 + 2},
                           {type: 'checkpoint', turns: [cur.view.turns[t - 1]], i: t * 10 + 3}]) applyEv(e);
        }
        document.querySelectorAll('#col .pvcards').forEach(r => { r.dataset.k = ''; r._redraw(); });      // drawn again: the same place
        return [...document.querySelectorAll('#col > .msg-user, #col .pvcards, #col .turnfoot')].map(n => n.matches('.pvcards') ? n.querySelector('.pvcm b').textContent : n.className.split(' ').pop()); }""")
    assert [x for x in got if x.startswith("Letter") or x == "turnfoot"] == ["Letter 1.docx", "turnfoot", "Letter 2.docx", "turnfoot"], got
    assert page.errors == [], page.errors


def test_the_model_button_says_automatic_beside_a_second_button_too(page):  # noqa: F811
    page.evaluate("""() => { S.models = Object.assign({}, S.models || {}, {models: [{id: 'm-one', name: 'Model One'}], default: 'm-one'});
        S.mode = 'chat'; syncMode?.(); newThread(); S.draft.harness = 'meshpool-auto'; S.draft.effort = ''; S.draft.model = ''; S.draft.mode = 'skip'; renderBar(); }""")
    assert page.is_visible("#aPill") and page.is_visible("#mPill .rectag") and page.inner_text("#mPill .rectag") == "automatic"
    page.click("#mPill")
    page.wait_for_selector(".modelmenu")
    assert "Automatic" in page.evaluate("() => document.querySelector('.modelmenu [aria-checked=true]').textContent")
    assert page.errors == [], page.errors


def test_a_saved_permission_is_in_sight_in_plain_words(page):  # noqa: F811
    page.evaluate("""() => post('/api/rules', {action: 'add', list: 'allow', rule: 'bash:git status*'}).then(() => openSettings('permissions'))""")
    page.wait_for_selector("#mbody .advrules")
    box = page.locator("#rulesBox")
    assert "Run git status" in box.inner_text() and "bash:git status" not in box.inner_text()
    assert not page.evaluate("() => document.querySelector('.advrules').open")
    box.locator("[data-rrm]").click()
    page.wait_for_function("() => !document.querySelector('#rulesBox [data-rrm]')")
    assert "Nothing saved yet." in box.inner_text() and page.errors == [], page.errors
