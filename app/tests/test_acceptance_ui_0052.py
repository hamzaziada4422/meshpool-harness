"""What a hands-on tester met on the page of 0.0.52, each in a real Chromium against the mock model (the app and page of
test_ws09_ui.py)."""
from __future__ import annotations

import time

from test_ws09_ui import _api, _make_chat, _open, app, page  # noqa: F401 - app and page are fixtures


def _start(app, text, mode="auto") -> str:  # noqa: F811
    """A chat whose first message is on its way."""
    v = _api(app, "/api/agent", {"workdir": app["proj"], "project_id": "", "harness": "meshpool-code", "kind": "code",
                                 "model": "", "mode": mode, "plan": False, "style": "", "task": text,
                                 "incognito": False, "memory_exclude": []})
    _api(app, f"/api/agent/{v['id']}/send", {"text": text, "images": [], "since": 1e9, "interrupt": False})
    return v["id"]


def test_a_busy_model_is_named_with_the_next_try_and_the_time_left(page, app):  # noqa: F811
    cid = _start(app, "FAULT:429 write the summary", mode="ask")
    _open(page, cid)
    page.evaluate("document.body.classList.add('calm')")             # the Chat page shows the same words
    line = "document.querySelector('#col .note.retry[data-busy] .dn')?.textContent || ''"
    page.wait_for_function(f"() => /busy/.test({line})", timeout=30000)
    said, notes, t0 = [], set(), time.time()
    while time.time() - t0 < 32:                                     # several tries, and past the 20 s of quiet
        said.append(page.evaluate(line))
        notes.add(page.evaluate("document.querySelector('#waitNote')?.textContent || ''"))
        page.wait_for_timeout(500)
    assert all("The AI service is busy" in x and "stops in about" in x for x in said), said
    assert any("Trying again in 1" in x for x in said) and all("5 min" in x or "4 min" in x for x in said), said
    assert notes == {""}                                             # no second line with a counter that starts again
    assert page.evaluate("document.querySelectorAll('#col .note.retry').length") == 1
    t0 = time.time()
    page.click("#col .note.retry [data-dstop]")
    page.wait_for_function("() => S.cur.view.state === 'idle'", timeout=5000)
    assert time.time() - t0 < 3
    page.wait_for_function("() => !document.querySelector('#col .note.retry')", timeout=5000)
    assert page.errors == [], page.errors


def test_the_busy_line_goes_when_the_model_answers_or_the_turn_ends(page, app):  # noqa: F811
    _open(page, _make_chat(app, "Say hello"))
    ap = lambda ev: page.evaluate("ev => applyEv(ev)", ev)  # noqa: E731
    n = lambda: page.evaluate("document.querySelectorAll('#col .note.retry').length")  # noqa: E731
    busy = {"type": "status", "busy": True, "retry": True, "text": "The model is busy (rate limited). Trying again in 3 s."}
    ap(busy)
    assert n() == 1
    ap({"type": "retry_ok"})
    assert n() == 0
    ap(busy)
    ap({"type": "error", "text": "The model is busy right now (rate limited). meshpool tried for 5 min, then stopped.",
        "again": True})
    assert n() == 0 and page.evaluate("!!document.querySelector('#col .note.bad [data-again]')")
    assert page.errors == [], page.errors


def _booted(page):  # noqa: F811
    page.wait_for_function("() => S.booted && S.cur && S.cur.view && !S.cur.view.prefill", timeout=30000)
    return page.evaluate("S.cur.id")


def test_a_reload_stays_in_the_chat_being_read_while_another_waits(page, app):  # noqa: F811
    reading = _make_chat(app, "Say hello")
    waiting = _start(app, "check the website of our lender", mode="ask")
    end = time.time() + 60
    while _api(app, f"/api/agent/{waiting}?since=0")["state"] != "waiting":
        assert time.time() < end, "the approval did not come"
        time.sleep(0.3)
    _open(page, reading)
    page.reload()
    assert _booted(page) == reading
    # the chat that waits is named in the sidebar, whichever list is showing, and one click opens it
    for mode in ("chat", "code"):
        page.evaluate("m => { S.mode = m; syncMode(); renderSide(); }", mode)
        assert "1 waiting for you" in page.inner_text("#sideList .cwait")
    page.evaluate("() => { S.mode = 'chat'; syncMode(); renderSide(); }")
    page.click("#sideList .cwait")
    page.wait_for_function("id => S.cur && S.cur.id === id", arg=waiting, timeout=10000)
    # a new window (the app opened again) and a server that started again: the chat that waits opens, as before
    _open(page, reading)
    pg2 = page.browser.new_page(viewport={"width": 1280, "height": 860})
    pg2.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
    pg2.goto(app["base"] + "/")
    assert _booted(pg2) == waiting
    pg2.close()
    page.evaluate("sessionStorage.setItem('mp_boot', 'an earlier start of the server')")
    page.reload()
    assert _booted(page) == waiting
    _api(app, f"/api/agent/{waiting}/stop", {})
    assert page.errors == [], page.errors


def test_the_access_words_say_what_the_code_does(page, app):  # noqa: F811
    """"Asks before changes" stood next to a chat that writes files without a question (the default since 0.0.18: only
    deletes, installs, the internet and other folders ask). It is true only with "Before every command and change"."""
    pill = "() => { S.mode = 'code'; syncMode(); newThread(); setMode('ask'); renderBar(); const b = document.querySelector('#aPill'); return [b.textContent.trim(), b.dataset.tip, MODES.ask[1]]; }"
    name, tip, desc = page.evaluate(pill)
    assert name == "Asks before risky steps" and "change" not in tip.lower(), (name, tip)
    assert "deletes" in tip and "installs" in tip and "deletes" in desc and "internet" in desc, (tip, desc)
    try:
        _api(app, "/api/settings", {"values": {"MH_SANDBOX_AUTO": "0"}})
        page.evaluate("loadSettings()")
        name, tip, desc = page.evaluate(pill)
        assert name == "Asks before changes" and "every" in tip and "every" in desc, (name, tip, desc)
    finally:
        _api(app, "/api/settings", {"values": {"MH_SANDBOX_AUTO": "1"}})
    page.evaluate("loadSettings()")
    assert page.evaluate(pill)[0] == "Asks before risky steps"
    assert page.errors == [], page.errors


def test_the_access_words_are_there_in_both_languages():
    import json
    from pathlib import Path
    d = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings"
    en, ar = (json.loads((d / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    for k in ("ask", "ask_all", "edits", "auto", "skip", "bypass"):
        for part in ("", "_tip", "_desc"):
            assert en[f"access.{k}{part}"] and ar[f"access.{k}{part}"] != en[f"access.{k}{part}"], k + part


ORDER = """() => { const f = [...document.querySelectorAll('#col .turnfoot')].pop(), out = [];
    for (let n = f && f.previousElementSibling; n && !n.matches('.msg-user'); n = n.previousElementSibling) out.unshift(n.className.split(' ')[0]);
    for (let n = f; n; n = n.nextElementSibling) out.push(n.className.split(' ')[0]);
    return out.filter(c => ['pvcards', 'turnfoot', 'after010'].includes(c)); }"""


def test_the_time_and_cost_line_stays_below_the_file_cards_when_the_chat_is_opened_again(page, app):  # noqa: F811
    """Below the cards while the reply ended, above them once the chat was drawn from its saved events. The cards belong to
    the answer: since 26 December 2026 they stand over the row of icons, as in Claude and ChatGPT."""
    cid = _start(app, "goal demo: write the launch plan")
    _open(page, cid)
    done = "() => S.cur && S.cur.view && S.cur.view.state === 'idle' && document.querySelector('#col .pvcards') && document.querySelector('#col .after010')"
    page.wait_for_function(done, timeout=60000)
    page.wait_for_timeout(1500)                                      # the checkpoint and the receipt are in
    assert page.evaluate(ORDER) == ["pvcards", "turnfoot", "after010"], "live"
    other = _make_chat(app, "Say hello")
    _open(page, other)
    _open(page, cid)
    page.wait_for_function(done, timeout=30000)
    assert page.evaluate(ORDER) == ["pvcards", "turnfoot", "after010"], "opened again"
    page.reload()
    page.wait_for_function(done, timeout=30000)
    assert page.evaluate(ORDER) == ["pvcards", "turnfoot", "after010"], "after a reload"
    assert page.errors == [], page.errors


def test_a_chat_name_that_is_too_long_says_so(page, app):  # noqa: F811
    """Typing in the sidebar's box stopped dead at 120 characters, and the name at the top was cut after it was saved."""
    cid = _make_chat(app, "Say hello")
    _open(page, cid)
    page.evaluate("() => { S.mode = 'code'; syncMode(); }")
    page.evaluate("loadThreads()")
    page.wait_for_selector(f'#sideList .th[data-id="{cid}"]')
    long = "Quarterly funding review " * 6                           # 150 characters
    title = lambda: _api(app, f"/api/agent/{cid}?since=0")["title"]  # noqa: E731
    toasts = lambda: page.evaluate("[...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' ')")  # noqa: E731

    page.evaluate("cid => startRename(cid)", cid)
    page.fill(".th .rn", "")
    page.type(".th .rn", long)
    assert page.input_value(".th .rn") == long                       # nothing typed goes missing without a word
    page.keyboard.press("Enter")
    page.wait_for_function("() => /up to 120 characters/.test([...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' '))", timeout=5000)
    page.wait_for_timeout(500)
    assert title() == long[:120].strip() == page.evaluate("S.threads.find(t => t.id === S.cur.id).title")

    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.evaluate("() => renameTop()")
    page.keyboard.type("Second " + long)
    page.keyboard.press("Enter")
    page.wait_for_function("() => /up to 120 characters/.test([...document.querySelectorAll('#toasts .toast')].map(t => t.textContent).join(' '))", timeout=5000)
    page.wait_for_timeout(500)
    assert title() == ("Second " + long)[:120].strip() == page.inner_text("#ttl").strip()
    assert page.evaluate("document.querySelector('#ttl').scrollLeft") == 0    # the name reads from its start again, not from where the typing ended

    page.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
    page.evaluate("cid => startRename(cid)", cid)
    page.fill(".th .rn", "Funding review")
    page.keyboard.press("Enter")
    page.wait_for_timeout(500)
    assert title() == "Funding review" and "120" not in toasts()
    assert page.errors == [], page.errors


def test_after_a_rename_the_next_words_go_to_the_message_box(page, app):  # noqa: F811
    """The name kept its edit frame and the focus, so what was typed next went nowhere."""
    _open(page, _make_chat(app, "Say hello"))
    for key, want in (("Enter", "Board pack"), ("Escape", "Board pack")):
        page.evaluate("() => renameTop()")
        page.keyboard.type("Board pack" if key == "Enter" else "Something else")
        page.keyboard.press(key)
        page.wait_for_function("w => S.cur.view.title === w", arg=want, timeout=5000)
        page.keyboard.type("hi")
        page.wait_for_timeout(300)
        assert page.input_value("#input") == "hi", key
        assert page.inner_text("#ttl") == want
        page.fill("#input", "")


def test_usage_does_not_call_a_cost_estimated_that_it_says_is_unknown(page, app):  # noqa: F811
    """"21 calls not priced" and below it "21 calls did not report their tokens, so ... their dollars are estimated"."""
    got = page.evaluate("""async () => {
        const api0 = window.api, real = await api('/api/usage'), out = [];
        for (const failed of [21, 20, 0]) {
          real.total = {...real.total, calls: 56, unpriced_calls: 21, failed_calls: failed, unreported_calls: 21, cost: 0.05};
          const f = window.fetch; window.fetch = async (u, o) => String(u).includes('/api/usage') ? new Response(JSON.stringify(real), {headers: {'Content-Type': 'application/json'}}) : f(u, o);
          await openSettings('usage'); await new Promise(r => setTimeout(r, 700));
          out.push(($$('.modal .pnote').map(x => x.textContent).find(x => x.includes('did not report')) || '').split(' did')[0]);
          window.fetch = f; closeSettings(); }
        return out; }""")
    assert got == ["", "1 call", "21 calls"], got
