"""What is on the screen is not taken away (0.0.52, from a design review). A finished reply left the chat when a check was
announced, and when no other reply came the turn ended without its answer. The pencil on a message removed the reply
and its files before a word was changed, with no way to cancel."""
from __future__ import annotations

import pytest

from test_look_polish_ui import LINE, LOOK, _play, _reply
from test_ws09_ui import _make_chat, _open, app, page  # noqa: F401 - app and page are fixtures

ASK = {"type": "user", "text": "make a deck"}
ROUND = {"type": "review_round", "round": 1}
END = {"type": "turn_end", "turn": {}}


@pytest.mark.parametrize("after", [
    [],
    [{"type": "assistant", "text": "Let me fix slide 2.", "streamed": False, "has_tools": True}],
    [{"type": "interrupted", "text": "Stopped."}],
])
def test_a_reply_that_is_checked_comes_back_when_no_other_one_follows(page, after):  # noqa: F811
    got = _play(page, [ASK, _reply("Your deck is ready: Coffee.pptx."), LOOK, ROUND, *after, END])
    assert "Your deck is ready: Coffee.pptx." in got["open"], got
    assert got["folded"] == [], got
    assert "Your deck is ready: Coffee.pptx." in got["log"], got                 # Copy and Export have it too
    assert page.evaluate("S.cur.lastText") == "Your deck is ready: Coffee.pptx."
    assert page.errors == [], page.errors


def test_a_reply_stays_on_the_screen_while_it_is_checked(page):  # noqa: F811
    got = _play(page, [ASK, _reply("Your deck is ready: Coffee.pptx."), LOOK, ROUND])
    assert got["open"] == ["Your deck is ready: Coffee.pptx."] and got["folded"] == [], got
    got = page.evaluate("""() => { const cur = S.cur; cur.q = [{type: 'text_delta', text: 'I made', i: 10}]; drainQ(cur, true);
        return $$('#col > .msg-ai').filter(e => e.offsetHeight).map(e => e.textContent.trim()); }""")
    assert got == ["Your deck is ready: Coffee.pptx."]                           # readable until the next one is there in full
    got = page.evaluate("""r => { const cur = S.cur; cur.q = [{...r, i: 11}]; drainQ(cur, true);
        return {open: $$('#col > .msg-ai').filter(e => e.offsetHeight).map(e => e.textContent.trim()), folded: $$('#col details.notedet').length}; }""", _reply("I made the deck again, with the figures on slide 2 put right: Coffee.pptx."))
    assert got["open"] == ["I made the deck again, with the figures on slide 2 put right: Coffee.pptx."] and got["folded"] <= 1, got


def test_a_checked_line_joins_the_reply_that_was_checked(page):  # noqa: F811
    got = _play(page, [ASK, _reply("Your deck is ready."), LOOK, ROUND, _reply(LINE, append=True), END])
    assert len(got["open"]) == 1 and got["open"][0].startswith("Your deck is ready.") and got["open"][0].endswith(LINE), got
    assert got["folded"] == [], got


def test_a_round_that_is_held_back_is_not_announced():
    """The look asks for another round inside the one message for all faults, so it never announces one itself; the round is
    said when that message goes out (0.0.55: until then the review order held the look's own round back)."""
    import inspect

    from meshpool_harness.agent import finish_faults, look
    assert inspect.signature(look._gate).parameters["announce_round"].default is True
    src = inspect.getsource(finish_faults)
    assert "announce_round=False" in src
    assert src.index("if found and may:") < src.index('self.emit({"type": "review_round"') < src.index("return True, final")


def _two(page, app):  # noqa: F811
    cid = _make_chat(app)
    _open(page, cid)
    page.wait_for_function("() => S.cur && !S.cur.busy && document.querySelector('#col .turnfoot')", timeout=40000)
    page.wait_for_timeout(800)
    return page.evaluate("() => [$$('#col .msg-user').length, $$('#col .msg-ai').length, userText($('#col .msg-user'))]")


def _pencil(page):  # noqa: F811
    page.hover("#col .msg-user >> nth=0")
    page.click("#col .msg-user >> nth=0 >> [data-ma='edit']")
    page.wait_for_selector("#col .msg-user.editing textarea", timeout=5000)


@pytest.mark.parametrize("how", ["Escape", "button"])
def test_editing_a_message_can_be_left_with_nothing_lost(page, app, how):  # noqa: F811
    was = _two(page, app)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and ("/rewind" in r.url or "/send" in r.url) else None)
    _pencil(page)
    assert page.input_value("#col .msg-user.editing textarea") == was[2]
    page.fill("#col .msg-user.editing textarea", "something else")
    if how == "Escape":
        page.keyboard.press("Escape")
    else:
        page.click("#col .msg-user.editing [data-me='no']")
    page.wait_for_timeout(600)
    assert page.evaluate("() => [$$('#col .msg-user').length, $$('#col .msg-ai').length, userText($('#col .msg-user'))]") == was
    assert page.locator(".medit").count() == 0 and sent == []
    assert page.evaluate("document.activeElement.dataset.ma") == "edit"           # the keyboard is back where it was
    assert page.errors == [], page.errors


def test_the_new_words_replace_the_message_and_a_draft_below_stays(page, app):  # noqa: F811
    was = _two(page, app)
    page.fill("#input", "a draft for later")
    _pencil(page)
    page.fill("#col .msg-user.editing textarea", "Say hello in one line")
    page.keyboard.press("Enter")
    page.wait_for_function("() => S.cur && !S.cur.busy && $$('#col .msg-user').length && userText($('#col .msg-user')) === 'Say hello in one line' && $('#col .turnfoot')",
                           timeout=40000)
    assert page.evaluate("() => $$('#col .msg-user').length") == was[0]
    assert page.input_value("#input") == "a draft for later"
    assert page.errors == [], page.errors


def test_working_does_not_come_back_after_the_reply_is_over(page):  # noqa: F811
    _play(page, [ASK, _reply("Your deck is ready."), END])
    shown = "() => { const c = S.cur; c.working = true; c.view = Object.assign(c.view || {}, {state: 'working'}); S.sendHold = 0; workTick(c); return !!$('#working'); }"
    assert page.evaluate(shown) is False                                         # the server is still putting things away
    page.evaluate("() => { S.cur.overAt = Date.now() - 4000; }")
    assert page.evaluate(shown) is True                                          # it goes on for long: say so
    page.evaluate("() => { S.cur.overAt = Date.now(); S.cur.q = [{type: 'user', text: 'and now a sheet', i: 20}]; drainQ(S.cur, true); }")
    assert page.evaluate(shown) is True                                          # the next message is work again


def test_one_timer_runs_while_it_works(page):  # noqa: F811
    _play(page, [ASK, {"type": "tool_start", "name": "read_file", "args": {"path": "a.txt"}, "id": "t1"}])
    page.evaluate("() => { const c = S.cur; c.working = true; c.since = Date.now() - 65000; c.view = Object.assign(c.view || {}, {state: 'working'}); if (c.group) c.group._t0 = Date.now() - 65000; workTick(c); }")
    got = page.evaluate("() => $$('#col *').filter(e => !e.children.length && /^\\d+ ?(m|s|min)\\b/.test(e.textContent.trim())).map(e => e.textContent)")
    assert len(got) == 1, got


def test_steps_with_nothing_between_them_are_one_line(page):  # noqa: F811
    step = lambda i: {"type": "tool_start", "name": "read_file", "summary": f"a{i}.txt", "id": f"t{i}"}  # noqa: E731
    end = lambda i: {"type": "tool_end", "name": "read_file", "id": f"t{i}", "ok": True, "output": "x"}  # noqa: E731
    _play(page, [ASK, step(1), end(1), _reply("A draft."), LOOK, ROUND, step(2), end(2), _reply("Done."), END])
    page.evaluate("() => { const c = $('#col'); $$('details.notedet', c).forEach(x => x.closest('#col > *').remove()); joinSteps(); }")
    got = page.evaluate("() => $$('#col > .work').map(g => [$('.wl', g).textContent, $$('.tool', g).length])")
    assert got == [["2 steps", 2]], got


def test_a_model_that_thinks_before_each_step_leaves_one_line_of_steps(page):  # noqa: F811
    """On the live model a deck read "Thinking...", "1 step", "Thinking...", "1 step", eight times, each still moving."""
    _play(page, [ASK])
    got = page.evaluate("""() => { const cur = S.cur, q = []; let i = 50;
      for (let k = 0; k < 4; k++) q.push({type: 'status', text: 'Thinking\u2026', i: i++}, {type: 'thought', text: 'hm', delta: true, i: i++},
        {type: 'tool_start', id: 'z' + k, name: 'shell', summary: 'ls', i: i++}, {type: 'tool_end', id: 'z' + k, name: 'shell', ok: true, output: '', i: i++});
      const before = $$('#col .work').length; cur.q = q; drainQ(cur, true);
      const notes = $$('#col .note').filter(n => /Thinking/.test(n.textContent)).length, activity = cur.activity;
      cur.q = [{type: 'status', text: 'Something to say', i: i++}, {type: 'tool_start', id: 'y', name: 'shell', summary: 'ls', i: i++}]; drainQ(cur, true);
      const w = $$('#col .work').slice(before); return {notes, groups: w.length, first: $('.wl', w[0]).textContent, moving: w.map(g => !!$('.gdots', g))}; }""")
    assert got == {"notes": 0, "groups": 2, "first": "4 steps", "moving": [False, True]}, got


def test_a_step_in_the_chats_own_folder_is_not_the_home_folder(tmp_path):
    from meshpool_harness.agent.core import plain_step
    root = "/home/ana/meshpool/chats/c1"
    cmd = f"python3 {root}/build.py"
    assert "home folder" in plain_step("bash", cmd)["done"]
    assert "home folder" not in plain_step("bash", cmd, root=root)["done"]
    assert "home folder" in plain_step("bash", "cat /home/ana/.ssh/id_rsa", root=root)["done"]
