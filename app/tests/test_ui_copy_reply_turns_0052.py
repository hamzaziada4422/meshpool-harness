"""Copy under a reply (B9), more than one turn in the chat: each button gives the reply it stands under, also after newer
turns, and a turn's steps and what they printed stay behind. No model is called. Skipped without Chromium."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_audit023 import app, page  # noqa: E402,F401  (the fixtures)
from test_ui_copy_reply_0052 import _open, _paste  # noqa: E402


def _two_turns(page):
    _open(page)
    page.evaluate("""() => { S.cur.ready = true; for (const e of [
        {type: 'user', text: 'first', i: 0}, {type: 'assistant', text: '**One** answer', i: 1}, {type: 'turn_end', i: 2},
        {type: 'user', text: 'second', i: 3}, {type: 'assistant', text: 'Let me look.', has_tools: true, i: 4},
        {type: 'tool_start', name: 'bash', id: 'a', summary: 'ls', i: 5}, {type: 'tool_end', name: 'bash', id: 'a', output: 'PRINTED BY A STEP', i: 6},
        {type: 'assistant', text: 'Final `two`\\n\\n```py\\nx = 1\\n```', i: 7}, {type: 'turn_end', i: 8}]) applyEv(e); }""")


def _press(page, n: int) -> str:
    page.evaluate("async () => { await navigator.clipboard.writeText('what was there before'); document.querySelectorAll('.toast').forEach(t => t.remove()); }")
    page.locator(".racts010 [data-ra=copy]").nth(n).click()
    page.wait_for_selector(".toast")
    return _paste(page)["text"]


def test_each_copy_button_gives_the_reply_it_stands_under(page):
    _two_turns(page)
    assert _press(page, 0) == "One answer"
    assert _press(page, 1) == "Final two\n\nx = 1"


def test_selecting_the_whole_chat_leaves_the_steps_behind(page):
    _two_turns(page)
    page.evaluate("() => { document.activeElement?.blur(); getSelection().selectAllChildren(document.querySelector('#col')); }")
    page.keyboard.press("Control+C")
    page.wait_for_timeout(200)
    text = _paste(page)["text"]
    assert [x for x in text.split("\n") if x] == ["first", "One answer", "second", "Let me look.", "Final two", "x = 1"], text
