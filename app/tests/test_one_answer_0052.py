"""Under each question there is one answer, it is the right one, and it is the same now and after reopening (UX study,
23 Dec 2026, UXREPLY). The page draws the events of a turn as they come and again from the start when a chat is reopened:
each test plays them both ways and compares what stands there."""
from __future__ import annotations

import pytest

from test_look_polish_ui import _reply
from test_ui_bugs018 import _fake_chat, app, page  # noqa: F401 - app and page are fixtures

ASK = {"type": "user", "text": "Now tell me about lakes", "t": 100.5}
NEXT = {"type": "user", "text": "and what about oceans", "t": 200.5}
END = {"type": "turn_end", "turn": {}}
STOP = {"type": "interrupted", "text": "Stopped. Send a message to continue."}
AGAIN = {"type": "reply_superseded"}
SEEN = """() => [...document.querySelectorAll('#col > *')].filter(e => !e.hidden && getComputedStyle(e).display !== 'none')
    .filter(e => /msg-|note|stepwarn|notedet/.test(e.className)).map(e => e.className.split(' ')[0] + ': ' + (e.querySelector('.stx, .b') || e).textContent.replace(/\\s+/g, ' ').trim())"""


def _d(text):
    return {"type": "text_delta", "text": text}


def _live(page, evs):  # noqa: F811
    """The events one by one, each drawn before the next comes, as in an open chat."""
    _fake_chat(page)
    page.evaluate("""evs => { const cur = S.cur; cur.ready = true;
        evs.forEach((e, i) => { cur.q = [Object.assign({i}, e)]; drainQ(cur, true); flushLive(cur); }); }""", evs)
    return page.evaluate(SEEN)


def _reopened(page, evs):  # noqa: F811
    """The same events into the column a reopened chat is built in, off the page (cur.stage), then shown."""
    _fake_chat(page)
    page.evaluate("""evs => { const cur = S.cur; cur.ready = false; beginStage(cur);
        cur.q = evs.filter(e => e.type !== 'text_delta' && e.type !== 'stream_reset').map((e, i) => Object.assign({i}, e)); drainQ(cur, true);
        const s = cur.stage; cur.stage = null; $('#col').replaceChildren(...s.childNodes); }""", evs)
    return page.evaluate(SEEN)


def _both(page, evs):  # noqa: F811
    live = _live(page, evs)
    assert _reopened(page, evs) == live
    assert page.errors == [], page.errors
    return live


# ------------------------------------------------------------------------------------------------ 1. after a stop
def test_the_next_answer_is_not_written_into_the_stopped_one(page):  # noqa: F811
    part = "Lakes are bodies of still water"
    got = _both(page, [ASK, _d("Lakes are bodies "), _d("of still water"), _reply(part, partial=True), STOP, END,
                       NEXT, _d("Oceans are salt."), _reply("Oceans are salt."), END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: " + part, "note: Stopped.",
                   "msg-user: and what about oceans", "msg-ai: Oceans are salt."]


@pytest.mark.parametrize("tail", [[STOP, END], []])
def test_it_holds_when_no_saved_copy_of_the_half_answer_came(page, tail):  # noqa: F811
    got = _live(page, [ASK, _d("Lakes are bodies"), *tail, NEXT, _d("Oceans are salt."), _reply("Oceans are salt."), END])
    assert [x for x in got if x.startswith("msg-ai")] == ["msg-ai: Lakes are bodies", "msg-ai: Oceans are salt."], got


def test_a_stop_after_a_failed_try_keeps_the_longer_text(page):  # noqa: F811
    got = _live(page, [ASK, _d("Lakes are bodies of still water"), {"type": "stream_reset"}, _d("Lakes"), STOP, END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: Lakes are bodies of still water", "note: Stopped. Try again"]
    assert page.evaluate("$$('#col .held').length") == 0


# ------------------------------------------------------------------------------------- 2 and 4. replaced and corrected
def test_a_replaced_answer_goes_and_only_the_last_one_stays(page):  # noqa: F811
    got = _both(page, [ASK, _reply("Done. The cover has the new wording."), AGAIN, _reply("Done. It is saved."), AGAIN,
                       _reply("The cover wording is unchanged."), END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: The cover wording is unchanged."]
    assert page.evaluate("S.cur.log.filter(e => e.type === 'assistant' && !e.folded).map(e => e.text)") == [
        "The cover wording is unchanged."]                                       # Copy and Export


def test_a_draft_that_was_checked_and_replaced_is_gone_in_a_reopened_chat_too(page):  # noqa: F811
    got = _both(page, [ASK, _reply("The deck is ready."), {"type": "review_round", "round": 1}, AGAIN,
                       _reply("Slide 4 now has its numbers, and the file is CFO deck.pptx."), END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: Slide 4 now has its numbers, and the file is CFO deck.pptx."]


@pytest.mark.parametrize("after", [[], [_reply("Let me look.", has_tools=True)]])
def test_a_replaced_answer_comes_back_when_no_other_one_follows(page, after):  # noqa: F811
    got = _both(page, [ASK, _reply("The deck is ready."), AGAIN, *after, END])
    assert "msg-ai: The deck is ready." in got, got


def test_the_corrected_answer_takes_the_place_of_its_words(page):  # noqa: F811
    full = "The deck is ready.\n\nOffice checks: a.pptx still fails 1 of meshpool's checks."
    got = _both(page, [ASK, _reply("The deck is ready. I will also do more."), {"type": "reply_trim", "text": full}, END])
    assert got == ["msg-user: Now tell me about lakes",
                   "msg-ai: The deck is ready.Office checks: a.pptx still fails 1 of meshpool's checks."]
    assert page.evaluate("[S.cur.lastText, S.cur.log.filter(e => e.type === 'assistant').map(e => e.text)]") == [full, [full]]


# ------------------------------------------------------------------------------------------------ 6, 7, 8. the stop line
def test_the_links_of_a_stopped_turn_go_with_the_next_message(page):  # noqa: F811
    cut = {"type": "interrupted", "restarted": True, "resend": "x", "text": "meshpool closed while this was running, so it "
           "stopped. The reply so far is above. Press Continue to pick it up, or send your message again."}
    got = _both(page, [ASK, cut, {"type": "turn_end", "synthetic": True}])
    assert got[-1].endswith("send your message again. Continue Put it back in the message box"), got
    assert _both(page, [ASK, cut, {"type": "turn_end", "synthetic": True}, NEXT])[1] == (
        "note: meshpool closed while this was running, so it stopped. The reply so far is above.")


def test_continue_is_pressed_once(page):  # noqa: F811
    _live(page, [ASK, {"type": "interrupted", "restarted": True, "resend": "x", "text": "meshpool closed."}])
    sent = page.evaluate("""() => { let n = 0; const was = window.sendNow; window.sendNow = () => { n++; };
        const b = $('#col [data-cont]'); b.click(); b.click(); window.sendNow = was; return [n, $$('#col [data-cont], #col [data-resend]').length]; }""")
    assert sent == [1, 0]


def test_a_stop_takes_the_waiting_lines_away_and_leaves_one_try_again(page):  # noqa: F811
    down = {"type": "status", "down": True, "text": "The model service does not answer. Trying again in 19 s."}
    slow = {"type": "status", "retry": True, "text": "The model had a problem. Trying again (2 of 5) in 4 s."}
    for ev in (down, slow):
        got = _both(page, [ASK, ev, STOP, END])
        assert got == ["msg-user: Now tell me about lakes", "note: Stopped. Try again"], got
        assert page.evaluate("$$('#col .note button').map(b => b.textContent)") == ["Try again"]
    asked = page.evaluate("""() => { const was = window.retryLast; let n = 0; window.retryLast = () => { n++; }; $('#col [data-again]').click(); window.retryLast = was; return n; }""")
    assert asked == 1


# ------------------------------------------------------------------------------------------------ 5. check this
def _box(page):  # noqa: F811
    return page.evaluate("$$('#col > .after010').map(b => $$('.check010', b).map(x => ($('.ck-l', x) || x).textContent.trim()))")


def test_the_check_is_one_line_under_the_answer_it_was_pressed_on(page):  # noqa: F811
    start, item = {"type": "review_start", "ask": 100.5}, {"requirement": "It names a source", "status": "not_met", "evidence": ""}
    done = {"type": "review", "forced": True, "ask": 100.5, "verdict": "partial", "met": 1, "total": 2, "items": [item]}
    two = [ASK, _reply("Lakes."), END, NEXT, _reply("Oceans."), END]
    _live(page, [*two, start])
    assert _box(page) == [["Checking..."]]
    _both(page, [*two, start, done])
    assert _box(page) == [["Checked: 1 of 2 points are met. Not done: It names a source"]]
    assert page.evaluate("$('#col > .after010').compareDocumentPosition($$('#col > .msg-user')[1]) & 4") == 4
    fail = {"type": "review", "forced": True, "ask": 200.5, "verdict": "error", "why_not": "time", "error": "it ran out of time"}
    _both(page, [*two, start, done, dict(fail)])
    assert _box(page)[1] == ["This could not be checked: it took too long."]


# ------------------------------------------------------------------------------------------------ 9. next steps
def _chip(n):
    return {"type": "insight", "card": {"type": "followup", "id": f"f{n}", "title": f"Step {n}", "action": {"label": f"Step {n}"}}}


def test_next_steps_stand_under_the_last_answer_only(page):  # noqa: F811
    posts = []
    page.on("request", lambda r: posts.append(r.url) if "/api/insights/act" in r.url else None)
    evs = [ASK, _reply("Lakes."), END, _chip(1), NEXT, _reply("Oceans."), END, _chip(2)]
    chips = "$$('#col .schip').map(x => x.textContent)"
    _live(page, evs)
    assert page.evaluate(chips) == ["Step 2"]
    page.wait_for_timeout(200)
    n = len(posts)
    _reopened(page, evs)
    assert page.evaluate(chips) == ["Step 2"]
    page.wait_for_timeout(200)
    assert len(posts) == n                                                        # drawn again, not shown again: no 404
    for bad in (STOP, {"type": "error", "text": "The model service had a problem."}):
        for how in (_live, _reopened):
            how(page, [ASK, _reply("Lakes."), bad, END, _chip(3)])
            assert page.evaluate(chips) == [], (bad, how)


# ------------------------------------------------------------------------------------------------ 10. who said it
def test_each_message_starts_with_a_heading_that_is_not_part_of_its_text(page):  # noqa: F811
    _both(page, [ASK, _d("Lakes"), _reply("Lakes are still water."), END])
    heads = page.get_by_role("heading", level=2)
    assert heads.filter(visible=True).count() >= 2
    assert page.get_by_role("heading", name="You said").count() == 1
    assert page.get_by_role("heading", name="meshpool said").count() == 1
    assert page.evaluate("$$('#col .who').every(h => h === h.parentElement.firstElementChild && h.offsetWidth <= 1)")
    text = page.evaluate("() => { const r = document.createRange(); r.selectNodeContents($('#col')); getSelection().removeAllRanges(); getSelection().addRange(r); return String(getSelection()) + $('#col').textContent; }")
    assert "said" not in text, text
