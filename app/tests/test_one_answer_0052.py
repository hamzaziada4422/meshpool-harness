"""Under each question there is one answer, it is the right one, and it is the same now and after reopening (UX study,
23 Dec 2026, UXREPLY). The page draws the events of a turn as they come and again from the start when a chat is reopened:
each test plays them both ways and compares what stands there."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from meshpool_harness.ui import agent_api as A
from test_look_polish_ui import _reply
from test_ui_bugs018 import _fake_chat, app, page  # noqa: F401 - app and page are fixtures

ASK = {"type": "user", "text": "Now tell me about lakes", "t": 100.5}
NEXT = {"type": "user", "text": "and what about oceans", "t": 200.5}
END = {"type": "turn_end", "turn": {}}
STOP = {"type": "interrupted", "text": "Stopped. Send a message to continue."}
AGAIN = {"type": "reply_superseded", "kind": "again"}      # to be written again
MORE = {"type": "reply_superseded", "kind": "more"}        # it stands, more was asked for
ON = {"type": "reply_continues"}                           # cut at the output limit, the rest follows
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
    full = "The deck is ready.\n\nOne thing to look at in a.pptx: Slide 1."
    got = _both(page, [ASK, _reply("The deck is ready. I will also do more."), {"type": "reply_trim", "text": full}, END])
    assert got == ["msg-user: Now tell me about lakes",
                   "msg-ai: The deck is ready. One thing to look at in a.pptx: Slide 1."]
    assert page.evaluate("[S.cur.lastText, S.cur.log.filter(e => e.type === 'assistant').map(e => e.text)]") == [full, [full]]


# ------------------------------------------------------------------------------------- nothing the person needs is lost
LONG = " ".join(f"Reason {i}: the tyre maker adds {i * 7} million in sales and keeps its own name." for i in range(12))
FULL = "The full comparison: option A costs 10, option B costs 12, option C costs 9 and is the best choice."
PIECE = "I am looking at the rest now and will"
OUT = "chatMarkdown().split('**meshpool**').slice(1).map(x => x.replace(/^\\s+|\\s*(---\\s*)?$/g, '').split('\\n\\n---')[0])"
COPY = "answerText(S.cur)"


@pytest.mark.parametrize("one,rest,whole", [
    ("Rome was founded in 753 BC, and the senate", "led the city.", "Rome was founded in 753 BC, and the senate led the city."),
    ("تأسست روما وكان مجلس", "الشيوخ يقود المدينة.", "تأسست روما وكان مجلس الشيوخ يقود المدينة."),
    ("罗马建于公元前", "七百五十三年。", "罗马建于公元前七百五十三年。"), ("```\nprint(to", "tal)\n```", "```\nprint(total)\n```"),
    ("The total is 12.", "5 million.", "The total is 12.5 million.")])
def test_an_answer_cut_at_the_output_limit_goes_on_in_the_same_bubble(page, one, rest, whole):  # noqa: F811
    from meshpool_harness.agent import sendback as SB
    assert SB.glue(one, rest) == whole
    assert page.evaluate("([a, b]) => a + cutGap(a, b) + b", [one, rest]) == whole
    if one.startswith("```"):
        return                                                                     # drawn as a code card
    evs = [ASK, _d(one), _reply(one), ON, _d(rest), _reply(whole, whole=True)]
    assert _live(page, evs[:5]) == ["msg-user: Now tell me about lakes", "msg-ai: " + whole]        # while it is written
    fixed = whole + " Checked."
    got = _both(page, [*evs, {"type": "reply_trim", "text": fixed}, END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: " + fixed]
    assert page.evaluate(OUT) == [fixed] and page.evaluate(COPY) == fixed


def test_a_stop_or_a_failed_try_in_the_rest_keeps_the_first_part(page):  # noqa: F811
    evs = [ASK, _reply("Rome was founded"), ON, _d("in 753 BC, and"), {"type": "stream_reset"}, _d("in")]
    assert _live(page, evs) == ["msg-user: Now tell me about lakes", "msg-ai: Rome was founded in 753 BC, and"]
    got = _both(page, [*evs, _reply("Rome was founded in 753 BC, and", whole=True, partial=True), STOP, END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: Rome was founded in 753 BC, and", "note: Stopped. Try again"]
    assert _both(page, [ASK, _reply("Rome was founded"), ON, STOP, END])[1] == "msg-ai: Rome was founded"
    # what comes next is not the rest after all: it is an answer of its own
    assert _both(page, [ASK, _reply("Rome was founded"), ON, _d("Sorry."), _reply("Sorry."), END])[1:] == [
        "msg-ai: Rome was founded", "msg-ai: Sorry."]


@pytest.mark.parametrize("sent", [[AGAIN], [{"type": "review_round", "round": 1}, AGAIN], [MORE]])
@pytest.mark.parametrize("end", [[STOP, END], [{"type": "error", "text": "The connection was lost."}, END]])
def test_a_finished_answer_is_not_replaced_by_a_piece(page, sent, end):  # noqa: F811
    got = _both(page, [ASK, _reply(FULL), *sent, _d(PIECE), _reply(PIECE, partial=True), *end])
    assert got[1:3] == ["msg-ai: " + FULL, "msg-ai: " + PIECE], got
    assert page.evaluate(OUT) == [FULL, PIECE] and page.evaluate(COPY) == FULL + "\n\n" + PIECE
    # the start of the same words again says nothing of its own
    cut = FULL[:60]
    kept = cut + "\n\n(This reply was cut off: the connection dropped.)"
    got = _both(page, [ASK, _reply(FULL), *sent, _d(cut), _reply(kept, partial=True), *end])
    assert [x for x in got if x.startswith("msg-ai")] == ["msg-ai: " + FULL], got
    assert page.evaluate(OUT) == [FULL] and page.evaluate(COPY) == FULL


def test_an_answer_that_came_whole_after_a_failed_try_does_not_say_it_stopped(page):  # noqa: F811
    lost = {"type": "status", "text": "Can't reach the model right now. Trying again (1 of 5)…", "retry": True}
    begin = [ASK, _d("The lakes are"), {"type": "stream_reset"}, lost]
    assert "stopped here" in _live(page, begin)[1]
    assert _live(page, [*begin, _d("The lakes are deep.")])[1] == "msg-ai: The lakes are deep."
    for x in (_reply("The lakes are deep."), _reply("The lakes")):
        assert [y for y in _both(page, [*begin, x, END]) if y.startswith("msg-ai")] == ["msg-ai: " + x["text"]]


def test_the_finished_answer_comes_back_when_no_copy_of_the_piece_came(page):  # noqa: F811
    got = _live(page, [ASK, _reply(FULL), AGAIN, _d(PIECE), STOP, END])
    assert got[1:3] == ["msg-ai: " + FULL, "msg-ai: " + PIECE], got


def test_an_answer_that_was_only_asked_to_go_on_stays(page):  # noqa: F811
    line = "I cannot build a file in this chat because the office tools did not start."
    got = _both(page, [ASK, _reply(LONG), MORE, _d(line), _reply(line), END])
    assert got == ["msg-user: Now tell me about lakes", "msg-ai: " + LONG, "msg-ai: " + line]
    assert page.evaluate(OUT) == [LONG, line] and page.evaluate(COPY) == LONG + "\n\n" + line
    # it is on the screen the whole time: nothing goes and comes back
    assert _live(page, [ASK, _reply(LONG), MORE, _d("I cannot")]) == ["msg-user: Now tell me about lakes", "msg-ai: " + LONG, "msg-ai: I cannot"]
    # the same words once more are one answer
    assert _both(page, [ASK, _reply(FULL), MORE, _reply("Done. " + FULL), END])[1:] == ["msg-ai: Done. " + FULL]
    # a chat saved before the kind was: as it always looked
    assert _both(page, [ASK, _reply(LONG), {"type": "reply_superseded"}, _reply(line), END]) == got


def test_a_short_answer_stays_when_one_more_step_was_asked_for(page):  # noqa: F811
    first, line = "price.py now rounds the total once, and the discount is taken before the tax, not after.", "The tests pass."
    step = {"type": "tool_start", "id": "c1", "name": "shell", "summary": "pytest"}, {"type": "tool_end", "id": "c1", "name": "shell", "ok": True}
    assert _both(page, [ASK, _reply(first), MORE, *step, _reply(line), END])[1:] == ["msg-ai: " + first, "msg-ai: " + line]
    assert page.evaluate(OUT) == [first, line] and page.evaluate(COPY) == first + "\n\n" + line
    # sent back to be written again, and only a line came: the first one is one click away, not gone
    assert _both(page, [ASK, _reply(first), AGAIN, _reply(line), END])[1:] == ["notedet: Draft before meshpool checked it" + first, "msg-ai: " + line]


RATE = ("price.py now rounds the total once, at the end, with Decimal instead of float, and the discount is taken before the tax, "
        "not after it. ")
WARN = "Please check the 14 percent rate: I took it from the old file and it may be out of date."


@pytest.mark.parametrize("first,last,stays", [
    (RATE + WARN, "The tests pass. " + RATE, True),                                  # the warning is only in the first one
    (LONG + " The rate is old.", "The tests pass. " + LONG, True),                       # a few words in a long answer
    ("The tax is not included. " + RATE, "The tests pass. The tax is included. " + RATE, True),
    ("It costs 12. " + RATE, "It costs 123. " + RATE, True), ("It costs 12. " + RATE, "It costs 12.5 now. " + RATE, True),
    ("It costs -5. " + RATE, "It costs 5. " + RATE, True),
    ("السعر لا يشمل الضريبة. راجع النسبة.", "نجحت الاختبارات. السعر لا يشمل الضريبة.", True), ("价格不含税。请检查税率。", "测试通过。价格不含税。", True),
    ("**Two changes**\n\n- The total is rounded once\n- The tax comes last", "The tests pass.\n\nTwo changes:\n1. The total is rounded once.\n2. The tax comes last.", False),
    (RATE + WARN, "The tests pass. " + WARN + " " + RATE, False), ("价格不含税。请检查税率。", "测试通过。价格不含税。请检查税率。", False)])
def test_what_only_the_first_answer_said_is_never_lost(page, first, last, stays):  # noqa: F811
    evs = [ASK, _reply(first), MORE, _d(last), _reply(last), END]
    n = len([x for x in _both(page, evs) if x.startswith("msg-ai")])
    assert n == (2 if stays else 1)
    both = [first.strip(), last.strip()] if stays else [last.strip()]
    assert page.evaluate(COPY) == "\n\n".join(both) and len(page.evaluate(OUT)) == n
    # the same when the answer was looked at before the note came
    assert len([x for x in _both(page, [ASK, _reply(first), {"type": "review_round", "round": 1}, *evs[2:]]) if x.startswith("msg-ai")]) == n


@pytest.mark.parametrize("sent", [AGAIN, MORE])
def test_a_piece_that_says_something_of_its_own_stays(page, sent):  # noqa: F811
    piece = "The tests fail. " + RATE[:90]
    assert [x for x in _both(page, [ASK, _reply(RATE + WARN), sent, _d(piece), _reply(piece, partial=True), STOP, END])
            if x.startswith("msg-ai")] == ["msg-ai: " + RATE + WARN, "msg-ai: " + piece]


def test_a_long_answer_replaced_by_a_line_is_one_click_away(page):  # noqa: F811
    line = "The totals on page 3 were wrong and are fixed."
    got = _both(page, [ASK, _reply(LONG), AGAIN, _reply(line), END])
    assert got == ["msg-user: Now tell me about lakes", "notedet: Draft before meshpool checked it" + LONG, "msg-ai: " + line]
    assert page.evaluate(OUT) == [line]
    page.evaluate("document.body.classList.add('calm')")                            # Chat mode hides the drafts of a look, not this
    fold = page.locator("#col details.fold > summary")
    assert fold.is_visible()
    fold.click()
    assert page.locator("#col details.fold .msg-ai").is_visible()
    assert _both(page, [ASK, _reply(LONG), AGAIN, _reply(LONG.replace("adds", "brings")), END])[1:] == ["msg-ai: " + LONG.replace("adds", "brings")]


def test_the_words_of_the_good_round_stand_once(page):  # noqa: F811
    """Item QR: the last round only complained, so the reply before it is the answer again. No fold with the same words."""
    evs = [ASK, _reply(LONG), AGAIN, _reply("One point is still open."), {"type": "reply_trim", "text": LONG, "settled": True}, END]
    assert _both(page, evs) == ["msg-user: Now tell me about lakes", "msg-ai: " + LONG]
    assert page.evaluate(OUT) == [LONG] and page.evaluate(COPY) == LONG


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
    sent = page.evaluate("""() => { const was = window.fetch, out = []; window.fetch = (u, o) => { if (o?.method === 'POST') out.push([String(u).split('/').pop(), JSON.parse(o.body).text]); return was('/nothing'); };
        const b = $('#col [data-cont]'); b.click(); b.click(); window.fetch = was; return out; }""")
    assert sent == [["send", "Continue where you left off."]]          # the links go when the message stands in the chat (the test above)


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


def test_asking_for_the_open_points_is_the_persons_own_message(page):  # noqa: F811
    item = {"requirement": "It names a source", "status": "not_met", "evidence": "no source"}
    done = {"type": "review", "forced": True, "ask": 100.5, "verdict": "partial", "met": 1, "total": 2, "items": [item], "fix": ["Name a source"]}
    _live(page, [ASK, _reply("Lakes."), END, done])
    for lang, begins in (("en", "These points are not done:"), ("ar", "هذه النقاط لم تكتمل:")):
        words = json.loads((Path(A.__file__).parent / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
        said = page.evaluate("""words => { const was = [window.sendNow, window.T]; window.sendNow = () => {}; window.T = k => words[k];
            $('#col .check010 [data-rv=fix]').click(); [window.sendNow, window.T] = was; const t = $('#input').value; $('#input').value = ''; return t; }""", words)
        assert said.startswith(begins) and "- It names a source (no source)" in said and "- Name a source" in said and "[" not in said, said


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


def test_the_apps_own_follow_ups_do_not_repeat_the_thinking_line(page):  # noqa: F811
    """The owner's chat showed "Thinking" again after each message the app had sent to the model by itself."""
    def think(t):
        return {"type": "thought", "text": t}
    old = "Go ahead, do not wait for me. This chat is in Bypass permissions, so carry on."
    evs = [ASK, think("First. "), _reply("Lakes are still water."), {"type": "user", "text": old}, think("Second. "),
           {"type": "user", "text": "[meshpool, not the person] Save the file.", "own": True}, think("Third."), _reply("The file is saved."), END,
           NEXT, think("Oceans."), _reply("Oceans are salt water."), END]
    count = "() => [...document.querySelectorAll('#col .think')].map(e => e.querySelector('div').textContent)"
    for draw in (_live, _reopened):
        said = draw(page, evs)
        assert page.evaluate(count) == ["First. Second. Third.", "Oceans."]
        assert len([x for x in said if x.startswith("msg-user")]) == 2 and "Go ahead" not in " ".join(said) and "[meshpool" not in " ".join(said)
    assert page.errors == []


# ---------------------------------------------------------------- a reply that somebody has begun to read never disappears
STEER = {"type": "user", "text": "And which months?", "steer": True}
STEP = [{"type": "tool_start", "id": "c1", "name": "shell", "summary": "check"}, {"type": "tool_end", "id": "c1", "name": "shell", "ok": True}]
FIXED = LONG.replace("Reason 3: the tyre maker", "Reason 3: the wheel maker")


def _seen_at_each_event(page, evs):  # noqa: F811
    _fake_chat(page)
    return page.evaluate("""([evs, seen]) => { const cur = S.cur, look = eval(seen); cur.ready = true;
        return evs.map((e, i) => { cur.q = [Object.assign({i}, e)]; drainQ(cur, true); flushLive(cur); return look(); }); }""", [evs, SEEN])


@pytest.mark.parametrize("kind", [[AGAIN], [{"type": "review_round", "round": 1}], [{"type": "review_round", "round": 1}, AGAIN]])
def test_a_reply_sent_back_is_readable_until_the_new_one_is_whole(page, kind):  # noqa: F811
    """A planner and an analyst: the list they were reading went as the next step began, and came back later inside another answer."""
    evs = [ASK, _reply(LONG), *kind, _d("I look at"), _reply("I look at it once more.", has_tools=True), *STEP, _d(FIXED[:300]), _d(FIXED[300:]), _reply(FIXED), END]
    seen = _seen_at_each_event(page, evs)
    for now in seen[1:-2]:
        assert "msg-ai: " + LONG in now, now
        assert not any(x.startswith("msg-ai: " + FIXED[:200]) for x in now if x != "msg-ai: " + LONG), now      # one answer, not two
    # with the answer on the screen the steps stay under it, so that it does not move; opened again they stand above it, in the order of the work
    assert sorted(x for x in seen[-1] if x.startswith("msg-ai")) == ["msg-ai: I look at it once more.", "msg-ai: " + FIXED]
    assert [x for x in _reopened(page, evs) if x.startswith("msg-ai")] == ["msg-ai: I look at it once more.", "msg-ai: " + FIXED]


def test_the_answer_to_an_added_question_leaves_the_first_answer(page):  # noqa: F811
    evs = [ASK, _reply(LONG), AGAIN, STEER, {"type": "steer_read"}, _d("All"), _reply("All twelve months.", has_tools=True), *STEP]
    seen = _seen_at_each_event(page, evs)
    assert all("msg-ai: " + LONG in now for now in seen[1:]) and "msg-ai: All" in seen[5], seen[5]
    # a short answer to the added question does not take its place, the same answer written again does
    got = [x for x in _both(page, [*evs, _d("It is"), _reply("It is all twelve months."), END]) if x.startswith("msg-ai")]
    assert got == ["msg-ai: " + LONG, "msg-ai: All twelve months.", "msg-ai: It is all twelve months."]
    assert page.evaluate(COPY) == LONG + "\n\nIt is all twelve months."
    last = [*evs, _reply(FIXED + " It is all twelve months."), END]
    assert sorted(_live(page, last)) == sorted(_reopened(page, last))
    got = [x for x in page.evaluate(SEEN) if x.startswith("msg-ai")]
    assert got == ["msg-ai: All twelve months.", "msg-ai: " + FIXED + " It is all twelve months."]


@pytest.mark.parametrize("text,stays", [(FIXED, False), ("The totals on page 3 were wrong and are fixed.", True)])
@pytest.mark.parametrize("high", [0, 90], ids=["its top in view", "its top above the window"])
@pytest.mark.parametrize("end", [False, True], ids=["went up", "at the end"])
def test_the_line_being_read_stays_when_the_new_reply_takes_its_place(page, text, stays, high, end):  # noqa: F811
    paras = lambda t: t.replace(" Reason", "\n\nReason")  # noqa: E731
    _fake_chat(page)
    got = page.evaluate("""async ([before, after, high, end]) => { const cur = S.cur, c = $('#conv'), raf = () => new Promise(f => requestAnimationFrame(() => setTimeout(f, 0))); cur.ready = true; S.settling = false; S.view = 'chat';
        $('#col').insertAdjacentHTML('beforeend', '<div style="height:1500px"></div>'); $('#col').insertAdjacentHTML('beforeend', `<style>#col .msg-ai p{min-height:${high}px}</style>`);
        const give = async evs => { for (const e of evs) { cur.q = [Object.assign({i: cur.log.length}, e)]; drainQ(cur, true); flushLive(cur); await raf(); await raf(); look(); } };
        const line = () => [...document.querySelectorAll('#col p')].find(p => p.textContent.startsWith(end ? 'Reason 11:' : 'Reason 6:')); let was = null, moved = 0, gone = 0;
        const look = () => { if (was === null) return; const l = line(); if (!l || !l.getClientRects().length) gone++; else { const y = l.getBoundingClientRect().top; moved = Math.max(moved, end ? y - was : Math.abs(y - was)); if (end) was = Math.min(was, y); } };
        await give(before); S.pinned = end; if (end) c.scrollTop = c.scrollHeight; else c.scrollTop += line().getBoundingClientRect().top - c.getBoundingClientRect().top - 120; S.convTop = c.scrollTop; S.pinned = end; await raf(); await raf();
        was = line().getBoundingClientRect().top; const above = line().closest('.msg-ai').getBoundingClientRect().top < c.getBoundingClientRect().top; await give(after); for (let i = 0; i < 20; i++) { await raf(); look(); }
        return {was, moved, gone, pinned: S.pinned, view: S.view, above: above}; }""", [[ASK, _reply(paras(LONG))], [AGAIN, _reply("I look at it.", has_tools=True), *STEP, _d(paras(text)), _reply(paras(text)), END], high, end])
    if end:                                                  # at the end new steps push the text up; it never comes back down
        got["gone"] = 0 if stays else got["gone"]
    assert got["gone"] == 0 and (stays or got["moved"] <= 1) and got["pinned"] == end and got["view"] == "chat" and got["above"] == bool(high) and page.errors == [], got
