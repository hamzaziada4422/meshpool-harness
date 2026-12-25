"""The quick window's page (swarm item G3). What is outside the page, and the whole contract: test_quick_window.py.

The design these tests hold to. The window shows the app's own page at /#quick; ui/quick.js and a few lines of CSS make it
small, and app.js only learns not to open the last chat:

- html[data-quick] is set before the first paint. #qbar carries #qNew, #qOpen ("Open in meshpool", once there is a chat) and
  #qClose. No sidebar, top bar, side panel or home cards. The cursor is in #input. #cbar is the ordinary one, so the
  microphone of G2 comes with it; nothing is built for it here.
- It starts with an empty chat and never writes mp_last_chat, so the main window keeps its own place.
- #qPic and #qSel add a screenshot and the selected text. Nothing is taken before the click. What was taken is a chip in
  #attachRow, to look at or throw away; nothing is sent. A missing permission is one sentence and [data-qneed], which opens
  the right settings page through the existing POST /api/permissions {id}.
- Esc closes what is open in the page, else hides the window. It never stops the work and never clears the box.
- #qOpen hands over through localStorage mp_quick_open {id, text, at}: the main page reads it on "storage" and on focus,
  opens the same chat with the words not yet sent, and forgets it. The small window starts a new chat.
- Settings > Appearance > Keyboard shortcuts has #qkRow: #qkKeys (press it, then the new keys), #qkOn. The sheet of Ctrl+/ names the
  key. [data-card=quick] on the home page explains it once, with Change and a cross.

/api/quick is a fake here, one per page: this computer has no shortcut to give."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import socket
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

SEL = "Revenue grew 12% in the third quarter."


def _png() -> str:
    from PIL import Image
    f = io.BytesIO()
    Image.new("RGB", (320, 200), "#3377cc").save(f, "PNG")
    return base64.b64encode(f.getvalue()).decode()


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("quick"), _port(), _port())
    yield a
    a.stop()


@pytest.fixture(scope="module")
def browser(app):
    with sync_api.sync_playwright() as pw:
        b, first = new_page(pw, app)
        first.close()
        yield b
        b.close()


@pytest.fixture
def ctx(app, browser):
    """Pages of one app: they share localStorage, as its two windows do."""
    c = browser.new_context()
    c.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
    c.asked, c.perms = [], []
    c.state = {"can": True, "reason": "", "on": True, "keys": "Ctrl+Alt+M", "taken": False, "told": True}
    c.answers = {"picture": {"name": "Screenshot.png", "mime": "image/png", "data": _png()}, "selection": {"text": SEL}}

    def quick(route):
        if route.request.method == "GET":
            return route.fulfill(json=c.state)
        body = route.request.post_data_json
        c.asked.append(body)
        act = body["action"]
        if act == "set" and body["keys"] == "Ctrl+Alt+K":
            return route.fulfill(json={**c.state, "error": "taken"})
        if act == "set":
            c.state["keys"] = body["keys"]
        if act == "turn":
            c.state["on"] = body["on"]
        if act == "told":
            c.state["told"] = True
        return route.fulfill(json=c.answers.get(act) or (dict(c.state) if act in ("set", "turn") else {"ok": True}))
    c.route("**/api/quick", quick)

    def perms(route):
        c.perms.append(route.request.post_data_json)
        return route.fulfill(json={"platform": "darwin", "rows": [], "note": "", "asking": False})
    c.route("**/api/permissions", perms)
    yield c
    c.close()


@contextlib.contextmanager
def _drawn_in(c, lang):
    """The page as the server draws it for the test suite's parked Arabic (MH_TEST_UI_LANG), in the one app of this file."""
    if lang == "ar":
        d = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
        en, ar = (json.loads((d / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
        js = "window.MP_STRINGS = " + json.dumps({"lang": "ar", "en": en, "cur": ar}) + ";\n" + (d / "i18n.js").read_text(encoding="utf-8")
        c.route("**/i18n.js*", lambda r: r.fulfill(body=js, content_type="application/javascript"))
    yield


def _page(c, app, where, w, h):
    pg = c.new_page()
    pg.set_viewport_size({"width": w, "height": h})
    pg.errors, pg.stops = [], []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("request", lambda r: pg.stops.append(r.url) if r.url.endswith("/stop") else None)
    pg.goto(app.base + "/" + where)
    pg.wait_for_function("() => S.booted", timeout=40000)
    return pg


def _main(c, app):
    return _page(c, app, "", 1280, 800)


def _quick(c, app, w=620, h=460):
    pg = _page(c, app, "#quick", w, h)
    if pg.evaluate("() => document.documentElement.dataset.quick === undefined"):
        pytest.fail("/#quick opens the whole app, there is no quick window")
    return pg


def _did(c):
    return [b["action"] for b in c.asked]


def _ask(pg, text):
    pg.fill("#input", text)
    # an earlier answer has its Copy already: a page loaded again before this message left gives its words back, rightly
    with pg.expect_response(lambda r: r.url.endswith("/send"), timeout=30000) as sent:
        pg.keyboard.press("Enter")
    sent.value.finished()
    pg.wait_for_selector("[data-ra=copy]", state="attached", timeout=60000)
    pg.wait_for_function("() => !cfg().busy", timeout=30000)


def _says(pg, key):
    said = pg.evaluate("k => T(k)", key)
    assert said != key, f"no words for {key}"
    pg.wait_for_function("s => document.body.innerText.includes(s)", arg=said.split("{")[0].strip(), timeout=8000)


FITS = """() => { const seen = e => e && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const out = []; for (const e of document.querySelectorAll('#qbar button, #qPic, #qSel, #input, #sendBtn')) { if (!seen(e)) continue;
    const r = e.getBoundingClientRect(); if (r.left < -1 || r.top < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) out.push(e.id); }
  return {out, wide: document.documentElement.scrollWidth - innerWidth, side: !!seen($('#side')), top: !!seen($('#topbar')), cards: !!seen($('.setupcard'))}; }"""


@pytest.mark.parametrize("size", [(620, 460), (420, 320)])
@pytest.mark.parametrize("lang,theme", [("en", "light"), ("ar", "dark")])
def test_it_is_small_whole_and_ready_to_type(ctx, app, size, lang, theme):
    with _drawn_in(ctx, lang):
        ctx.add_init_script(f"localStorage.setItem('mp_theme', JSON.stringify('{theme}'))")
        pg = _quick(ctx, app, *size)
        assert pg.evaluate(FITS) == {"out": [], "wide": 0, "side": False, "top": False, "cards": False}
        assert pg.evaluate("() => $('#composer').getBoundingClientRect().width / innerWidth") > .85, "the box is not as wide as the window"
        assert pg.evaluate("() => document.activeElement.id") == "input"
        assert pg.evaluate("() => document.documentElement.dir") == ("rtl" if lang == "ar" else "ltr")
        for b in ("#qPic", "#qSel", "#qClose", "#qNew"):
            assert pg.locator(b).is_visible() and (pg.get_attribute(b, "aria-label") or pg.inner_text(b)).strip()
        assert not pg.errors and _did(ctx) == [], "nothing is taken or asked by opening it"


LONG = "\n".join(f"line {i}" for i in range(25))
REACH = """() => ['#qClose', '#input', '#attBtn', '#qPic', '#qSel', '#sendBtn', '.att-chip', '#qNote button'].filter(s => { const e = $(s); if (!e) return false;
  const r = e.getBoundingClientRect(); return r.top < 0 || r.bottom > innerHeight || r.right > innerWidth || !e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); })"""


@pytest.mark.parametrize("size", [(640, 480), (420, 320), (404, 281)])     # 281: the smallest window on Windows, without its title bar
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_send_stays_in_reach_whatever_is_in_the_box(ctx, app, size, lang):
    """Pasted text and pictures used to push Send out of the window, where nothing scrolled."""
    with _drawn_in(ctx, lang):
        pg = _quick(ctx, app, *size)

        def reach(when):
            pg.wait_for_timeout(200)
            assert pg.evaluate(REACH) == [], when
        pg.click("#qPic")
        pg.wait_for_selector(".qpic")
        reach("one screenshot")
        pg.fill("#input", LONG)
        reach("a screenshot and a long text")
        assert pg.evaluate("() => $('#input').clientHeight") >= 40
        pg.mouse.move(*[pg.evaluate("k => { const r = $('#input').getBoundingClientRect(); return k ? r.y + r.height / 2 : r.x + r.width / 2; }", k) for k in (0, 1)])
        pg.evaluate("() => { $('#input').scrollTop = 0; }")
        pg.mouse.wheel(0, 200)
        pg.wait_for_function("() => $('#input').scrollTop > 0", timeout=3000)
        pg.click("#qSel")
        pg.wait_for_selector("#attachRow [data-paste]")
        pg.click("#qPic")
        pg.wait_for_function("() => $$('.att-chip').length === 3")
        pg.wait_for_timeout(200)
        seen = pg.evaluate("() => { const b = $('#attachRow').getBoundingClientRect(), r = $$('.att-chip').at(-1).getBoundingClientRect(); return r.top >= b.top - 1 && r.bottom <= b.bottom + 1; }")
        assert seen, "what was just taken is not the one in sight"
        ctx.answers["picture"] = {"need": "screen"}
        pg.click("#qPic")
        pg.wait_for_selector("[data-qneed]")
        out = [x for x in pg.evaluate(REACH) if x != ".att-chip"]      # the first of three has scrolled away
        assert out == [], "with a sentence about a permission"
        pg.click("#sendBtn")
        pg.wait_for_function("() => S.cur && !cfg().busy", timeout=60000)
        pg.fill("#input", LONG)
        reach("a long text under an answer")
        assert pg.evaluate("() => $('#conv').clientHeight / innerHeight") > .15 and not pg.is_visible("#qNote"), "the answer is covered"
        assert not pg.errors


DECK = """() => { S.cur.ready = true; const at = S.cur.total || 900;
  [{type: 'user', text: 'make a deck'}, {type: 'assistant', text: 'Built.'}, {type: 'turn_end'},
   {type: 'deck_preview', deck: 'SME.pptx', path: '/w/SME.pptx', rel: 'SME.pptx', slides: 9, images: ['j/s1.png'], checks: 'ok', not_checked: [], failed: 0, details: [], alternatives: {}}]
  .forEach((e, i) => applyEv({...e, i: at + i})); }"""


def test_a_finished_deck_waits_there_and_pulls_nothing_to_the_front(ctx, app):
    """Wider than 980 a finished deck opens by itself. Here that raised the main window over the app being worked in."""
    main = _main(ctx, app)
    _ask(main, "main work")
    was = main.evaluate("() => S.cur.id")
    pg = _quick(ctx, app, 1100, 700)
    _ask(pg, "Say hello")
    chat = pg.evaluate("() => S.cur.id")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    pg.evaluate(DECK)
    pg.wait_for_selector(".deckres010")
    pg.wait_for_timeout(800)
    assert _did(ctx) == ["hide"] and main.evaluate("() => S.cur.id") == was and not main.evaluate("() => PVX.open")
    pg.click(".deckres010 [data-dr=open]")
    main.wait_for_function("id => S.cur?.id === id && PVX.open && PVX.path === 'SME.pptx'", arg=chat, timeout=8000)
    assert _did(ctx) == ["hide", "open"], "asked for by a click it opens there"


@pytest.fixture
def said(ctx):
    out = []
    ctx.route("**/api/notify", lambda r: (out.append(r.request.post_data_json), r.fulfill(json={"ok": True})))
    return out


def _eyes(pg, on):                                       # every page here says it has the keyboard, so a test has to say which one
    pg.evaluate("on => { document.hasFocus = () => on; dispatchEvent(new Event(on ? 'focus' : 'blur')); }", on)


def _finish(who, *others):
    """A chat of `who` that works and finishes, seen by every page's look at the list."""
    who.fill("#input", "count slowly")
    who.keyboard.press("Enter")
    who.wait_for_function("() => S.cur && cfg().busy", timeout=20000)
    chat = who.evaluate("() => S.cur.id")
    for p in (who, *others):
        p.evaluate("() => loadThreads()")
        assert p.evaluate("id => S.threads.find(t => t.id === id).state", chat) == "working"
    return chat


def _over(pg, chat, *all_pages):
    pg.wait_for_function("() => !cfg().busy", timeout=60000)
    for p in all_pages:                                  # both at the same moment, the worst case
        p.evaluate("() => { loadThreads(); }")
    for p in all_pages:
        p.wait_for_function("id => S.threads.find(t => t.id === id)?.state !== 'working'", arg=chat, timeout=8000)
    pg.wait_for_timeout(5000)


@pytest.mark.parametrize("where", ["main", "quick"])
def test_a_finished_chat_is_said_once_when_nobody_looks(ctx, app, said, where):
    main, pg = _main(ctx, app), _quick(ctx, app)
    who = main if where == "main" else pg
    for _ in range(2):                                   # and the next one is said again
        said.clear()
        _eyes(main, False)
        _eyes(pg, False)
        chat = _finish(who, main, pg)
        _over(who, chat, main, pg)
        assert [s["body"] for s in said] == ["Finished"]


def test_two_lists_asked_for_at_once_say_it_once(ctx, app, said):
    """The main window alone: the end of a turn and the clock both ask for the list, and both used to say "Finished"."""
    ctx.state["can"] = False
    main = _main(ctx, app)
    _eyes(main, False)
    chat = _finish(main)
    main.evaluate("""async id => { while ((await api('/api/agent?limit=300')).sessions.find(t => t.id === id).state === 'working') await new Promise(ok => setTimeout(ok, 50));
        await Promise.all([loadThreads(), loadThreads(), loadThreads()]); }""", chat)
    main.wait_for_timeout(1000)
    assert len(said) == 1


def test_nothing_is_said_of_the_answer_being_read(ctx, app, said):
    main, pg = _main(ctx, app), _quick(ctx, app)
    _eyes(main, False)
    _eyes(pg, True)
    chat = _finish(pg, main)
    _over(pg, chat, pg)
    _eyes(pg, False)                                     # read, and on to another app before the main window looked
    main.evaluate("() => loadThreads()")
    main.wait_for_timeout(1500)
    assert said == []
    _eyes(main, True)                                    # the main window in front, the small one behind it
    _over(main, _finish(main, pg), main, pg)
    assert said == []


def test_another_chat_is_said_while_the_small_window_is_read(ctx, app, said):
    main, pg = _main(ctx, app), _quick(ctx, app)
    _eyes(main, False)
    _eyes(pg, True)
    _over(main, _finish(main, pg), main, pg)
    assert [s["body"] for s in said] == ["Finished"], "it has no list of chats to see it in"


def test_left_with_esc_the_answer_is_said_when_it_comes(ctx, app, said):
    main, pg = _main(ctx, app), _quick(ctx, app)
    _eyes(main, False)
    chat = _finish(pg, main)
    pg.keyboard.press("Escape")
    _eyes(pg, False)
    _over(pg, chat, main, pg)
    assert [s["body"] for s in said] == ["Finished"]


def test_the_answer_arrives_there_and_the_main_window_keeps_its_place(ctx, app):
    main = _main(ctx, app)
    _ask(main, "Say hello from the main window")
    was = main.evaluate("() => S.cur.id")
    pg = _quick(ctx, app)
    assert pg.evaluate("() => S.cur") is None, "it starts with an empty chat, not the last one"
    _ask(pg, "Say hello from the small one")
    assert pg.evaluate("() => S.cur.id") != was
    assert main.evaluate("() => [S.cur.id, store('last_chat')]") == [was, was]


def test_open_in_meshpool_moves_the_same_chat_with_what_was_typed(ctx, app):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    assert not pg.locator("#qOpen").is_visible(), "there is no chat to open yet"
    _ask(pg, "Say hello")
    chat = pg.evaluate("() => S.cur.id")
    pg.fill("#input", "and then")
    pg.click("#qOpen")
    main.wait_for_function("id => S.cur?.id === id && $('#input').value === 'and then'", arg=chat, timeout=8000)
    assert _did(ctx) == ["open"] and pg.evaluate("() => S.cur === null && $('#input').value === ''")
    assert main.evaluate("() => localStorage.getItem('mp_quick_open')") is None


def test_esc_hides_it_keeps_the_words_and_leaves_the_work_alone(ctx, app):
    pg = _quick(ctx, app)
    pg.fill("#input", "half a thought")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    assert _did(ctx) == ["hide"] and pg.input_value("#input") == "half a thought"
    pg.reload()
    pg.wait_for_function("() => S.booted", timeout=40000)
    assert pg.input_value("#input") == "half a thought", "gone after the page was loaded again"
    pg.fill("#input", "Slow research job")
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => cfg().busy", timeout=20000)
    ctx.asked.clear()
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(500)
    assert _did(ctx) == ["hide"] and pg.stops == [], "Esc stopped the work"


@pytest.fixture
def old_arabic(app):
    """Someone's choice of Arabic from before 0.0.54, saved again while both windows are open: nobody is moved by it."""
    def save(main):
        app.api("/api/settings", {"values": {"MH_UI_LANG": "ar"}})
        main.evaluate("() => store('ui_lang', 'ar')")
        assert main.evaluate("async () => { await openSettings('appearance'); const n = !!$('#apLang'); closeSettings(); return n; }") is False
    yield save
    app.api("/api/settings", {"values": {"MH_UI_LANG": ""}})


def _in(pg, want):
    pg.wait_for_function("w => window.MP_LANG === w && typeof S !== 'undefined' && S.booted", arg=want, timeout=40000)


HELD = "() => [S.cur?.id || null, $('#input').value, S.attachments.map(a => a.text || a.name), $$('#attachRow .att-chip').length]"


def _holds(pg, chat, words, files):
    want, now = [chat, words, files, len(files)], None
    for _ in range(40):
        now = pg.evaluate(HELD)
        if now == want:
            return
        pg.wait_for_timeout(200)
    assert now == want


@pytest.mark.parametrize("chat", [True, False])
def test_nothing_unsent_is_lost_when_the_page_loads_again(ctx, app, chat):
    """The window loaded again was an empty new chat, without a word."""
    main = _main(ctx, app)
    _ask(main, "Say hello from the main window")
    main.fill("#input", "main words")
    was = main.evaluate("() => S.cur.id")
    pg = _quick(ctx, app)
    if chat:
        _ask(pg, "Say hello")
    mine = pg.evaluate("() => S.cur?.id || null")
    pg.fill("#input", "typed and closed")
    pg.click("#qPic")
    pg.wait_for_selector("#attachRow .att-chip img")
    pg.click("#qSel")
    pg.wait_for_selector("#attachRow [data-paste]")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    pg.reload()
    _in(pg, "en")
    _holds(pg, mine, "typed and closed", ["Screenshot.png", SEL])
    if chat:
        pg.wait_for_selector("#col [data-ra=copy]", state="attached", timeout=8000)
        assert pg.locator("#qOpen").is_visible()
    main.wait_for_function("id => S.cur?.id === id && $('#input').value === 'main words'", arg=was, timeout=8000)
    # it is sent once, and then there is nothing left to bring back
    pg.click("#sendBtn")
    pg.wait_for_function("n => S.cur && !cfg().busy && $$('#col .msg-user').length === n && $$('#col [data-ra=copy]').length === n", arg=2 if chat else 1, timeout=60000)
    now = pg.evaluate("() => S.cur.id")
    assert not chat or now == mine
    pg.reload()
    pg.wait_for_function("() => S.booted", timeout=40000)
    pg.wait_for_timeout(500)
    _holds(pg, now, "", [])
    assert not pg.errors and not main.errors


def test_an_old_choice_of_arabic_disturbs_neither_the_work_nor_the_person(ctx, app, old_arabic):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    pg.fill("#input", "count slowly")
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => cfg().busy", timeout=20000)
    pg.fill("#input", "and then")
    pg.evaluate("() => { window.stay = 1; S.cur.view.state = 'working'; clearTimeout(S.cur.pollT); }")
    chat = pg.evaluate("() => S.cur.id")
    old_arabic(main)
    pg.wait_for_function("() => !cfg().busy", timeout=60000)
    _eyes(pg, False)
    pg.wait_for_timeout(4500)
    assert pg.evaluate("() => [window.stay, MP_LANG]") == [1, "en"], "it loaded again"
    _holds(pg, chat, "and then", [])
    assert pg.stops == []


def test_a_picture_that_cannot_be_put_by_is_not_given_up(ctx, app, old_arabic):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    pg.evaluate("() => { indexedDB.open = () => { throw new Error('no disk'); }; window.stay = 1; }")
    pg.click("#qPic")
    pg.wait_for_selector("#attachRow .att-chip img")
    old_arabic(main)
    _eyes(pg, False)
    pg.wait_for_timeout(5000)
    assert pg.evaluate("() => [window.stay, S.attachments.length]") == [1, 1]
    pg.click("#attachRow .att-chip button")
    assert pg.evaluate("() => [window.stay, S.attachments.length, MP_LANG]") == [1, 0, "en"]


def test_words_typed_while_it_loads_again_join_the_older_ones(ctx, app):
    pg = _quick(ctx, app)
    _ask(pg, "Say hello")
    chat = pg.evaluate("() => S.cur.id")
    pg.fill("#input", "older words")
    held = []
    ctx.route("**/api/settings", lambda r: held.append(r))
    pg.reload(wait_until="commit")
    pg.wait_for_selector("#input")
    pg.fill("#input", "newer words")
    pg.keyboard.press("Enter")
    ctx.unroute("**/api/settings")
    for r in held:
        r.continue_()
    pg.wait_for_function("() => S.booted", timeout=40000)
    pg.wait_for_timeout(800)
    _holds(pg, chat, "older words\nnewer words", [])
    assert pg.locator("#col .msg-user").count() == 1, "words that came back were sent without a look at them"
    pg.click("#qNew")
    assert pg.input_value("#input") == ""


def test_a_new_window_starts_clean(ctx, app):
    pg = _quick(ctx, app)
    pg.click("#qPic")
    pg.wait_for_selector("#attachRow .att-chip img")
    pg.wait_for_timeout(300)
    pg.close()
    pg = _quick(ctx, app)
    pg.wait_for_timeout(500)
    _holds(pg, None, "", [])
    pg.reload()
    pg.wait_for_function("() => S.booted", timeout=40000)
    pg.wait_for_timeout(500)
    _holds(pg, None, "", [])


def test_a_chat_deleted_meanwhile_leaves_its_unsent_words_in_a_new_one(ctx, app):
    q = _quick(ctx, app)
    _ask(q, "Say hello")
    q.click("#qPic")
    q.wait_for_selector("#attachRow .att-chip")
    q.fill("#input", "still mine")
    q.evaluate("() => post('/api/threads/' + S.cur.id, {action: 'delete'})")
    q.reload()
    q.wait_for_function("() => S.booted", timeout=40000)
    _holds(q, None, "still mine", ["Screenshot.png"])
    assert not q.errors


@pytest.mark.parametrize("how", ["sent", "handed over"])
def test_what_left_the_window_does_not_come_back(ctx, app, how):
    _main(ctx, app)
    q = _quick(ctx, app)
    _ask(q, "Say hello")
    chat = q.evaluate("() => S.cur.id")
    q.click("#qPic")
    q.wait_for_selector("#attachRow .att-chip")
    if how == "sent":
        _ask(q, "Look at this")
    else:
        q.fill("#input", "and this")
        q.click("#qOpen")
        q.wait_for_function("() => !S.cur")
    q.reload()
    q.wait_for_function("() => S.booted", timeout=40000)
    q.wait_for_timeout(500)
    _holds(q, chat if how == "sent" else None, "", [])


def test_esc_closes_an_open_menu_first(ctx, app):
    pg = _quick(ctx, app)
    pg.click("#attBtn")
    pg.wait_for_selector("#ctx")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)
    assert not pg.query_selector("#ctx") and _did(ctx) == []


def test_a_screenshot_is_shown_before_it_is_sent(ctx, app):
    pg = _quick(ctx, app)
    pg.fill("#input", "what is this?")
    pg.click("#qPic")
    pg.wait_for_selector("#attachRow .att-chip img", timeout=8000)
    assert pg.evaluate("() => $('#attachRow img').getBoundingClientRect().width") >= 96, "too small to see what is on it"
    assert pg.evaluate("() => S.cur") is None and pg.input_value("#input") == "what is this?"
    pg.click("#attachRow .att-chip button")
    assert pg.locator("#attachRow .att-chip").count() == 0


def test_the_selected_text_is_shown_before_it_is_sent(ctx, app):
    pg = _quick(ctx, app)
    pg.click("#qSel")
    pg.wait_for_selector("#attachRow [data-paste]", timeout=8000)
    assert SEL[:20] in pg.inner_text("#attachRow") and pg.evaluate("() => S.cur") is None


@pytest.mark.parametrize("btn,act,need", [("#qPic", "picture", "screen"), ("#qSel", "selection", "accessibility")])
def test_a_missing_permission_is_one_sentence_and_the_way_there(ctx, app, btn, act, need):
    ctx.answers[act] = {"need": need}
    pg = _quick(ctx, app)
    pg.click(btn)
    _says(pg, "quick.need_" + need)
    pg.click("[data-qneed]")
    pg.wait_for_timeout(300)
    assert ctx.perms[-1] == {"id": need} and pg.locator("#attachRow .att-chip").count() == 0


@pytest.mark.parametrize("btn,act,answer,key", [("#qPic", "picture", {"error": "failed"}, "quick.failed"),
                                                ("#qSel", "selection", {"text": ""}, "quick.nothing_selected"),
                                                ("#qPic", "picture", {"cancelled": True}, "")])
def test_nothing_to_add_is_said_and_a_cancel_is_quiet(ctx, app, btn, act, answer, key):
    ctx.answers[act] = answer
    pg = _quick(ctx, app)
    pg.click(btn)
    if key:
        _says(pg, key)
    else:
        pg.wait_for_timeout(400)
        assert not pg.query_selector(".toast")
    assert pg.locator("#attachRow .att-chip").count() == 0 and pg.is_enabled(btn)


@pytest.mark.parametrize("where", ["#quick", ""])
def test_text_dropped_on_the_box_goes_into_it(ctx, app, where):
    """Found on the way, in the main window too: the box takes the drop and looks only at its files, so words dragged from
    another app are gone (app.js, the drop listener of #composer)."""
    pg = _quick(ctx, app) if where else _main(ctx, app)
    took = pg.evaluate("""s => { const d = new DataTransfer(); d.setData('text/plain', s);
        const e = new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: d}); $('#input').dispatchEvent(e);
        return {taken: e.defaultPrevented, box: $('#input').value}; }""", SEL)
    assert SEL in took["box"] or not took["taken"], "the drop was taken and the words thrown away"


def test_the_key_is_changed_and_switched_off_with_the_other_shortcuts(ctx, app):
    pg = _main(ctx, app)
    pg.evaluate("() => openSettings('appearance')")
    if not pg.locator("#qkRow").count():
        pg.wait_for_timeout(800)
    assert pg.locator("#qkRow").count() == 1, "Keyboard shortcuts says nothing of the quick window"
    assert "M" in pg.inner_text("#qkKeys")
    pg.click("#qkKeys")
    pg.keyboard.press("Control+Alt+k")
    _says(pg, "quick.taken")
    assert "M" in pg.inner_text("#qkKeys"), "the old key is still the one that works"
    pg.click("#qkKeys")
    pg.keyboard.press("Control+Alt+j")
    pg.wait_for_function("() => $('#qkKeys').innerText.includes('J')", timeout=5000)
    pg.click("#qkKeys")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    assert pg.locator("#qkRow").count() == 1 and "J" in pg.inner_text("#qkKeys"), "Esc ends the choosing, not Settings"
    pg.click("#qkOn")
    pg.wait_for_timeout(300)
    assert [b for b in ctx.asked if b["action"] != "told"] == [{"action": "set", "keys": "Ctrl+Alt+K"}, {"action": "set", "keys": "Ctrl+Alt+J"}, {"action": "turn", "on": False}]


def test_the_sheet_of_shortcuts_names_it(ctx, app):
    pg = _main(ctx, app)
    pg.evaluate("() => showKeys()")
    _says(pg, "quick.row")


def test_a_new_user_is_told_once(ctx, app):
    ctx.state["told"] = False
    pg = _main(ctx, app)
    pg.evaluate("() => newThread()")
    card = pg.locator("[data-card=quick]")
    try:
        card.wait_for(timeout=6000)
    except sync_api.TimeoutError:
        pytest.fail("the home page says nothing of the quick window")
    assert "M" in card.inner_text()
    card.locator("#cardX").click()
    pg.evaluate("() => newThread()")
    pg.wait_for_timeout(600)
    assert _did(ctx) == ["told"] and card.count() == 0


def test_where_it_cannot_be_the_settings_say_why_and_home_is_quiet(ctx, app):
    ctx.state.update(can=False, reason="linux", on=False, told=False)
    pg = _main(ctx, app)
    pg.evaluate("() => newThread()")
    pg.wait_for_timeout(600)
    assert pg.locator("[data-card=quick]").count() == 0
    pg.evaluate("() => openSettings('appearance')")
    _says(pg, "quick.not_linux")
    assert pg.locator("#qkKeys, #qkOn").count() == 0


def test_what_is_attached_and_not_sent_goes_along(ctx, app):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    _ask(pg, "Say hello")
    pg.click("#qPic")
    pg.wait_for_selector("#attachRow .att-chip img")
    pg.click("#qOpen")
    main.wait_for_function("() => S.attachments.length === 1 && S.attachments[0].image && $('#attachRow img')", timeout=8000)
    assert pg.evaluate("() => S.attachments.length") == 0


def test_only_a_part_of_the_picture_is_kept(ctx, app):
    pg = _quick(ctx, app)
    pg.click("#qPic")
    pg.wait_for_selector(".qpic")
    pg.focus(".qpic")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(500)                             # the window has stopped moving
    r = pg.locator(".qshot img").bounding_box()
    assert r["x"] >= 0 and r["y"] + r["height"] <= 460 and pg.is_disabled("[data-a=part]")
    pg.mouse.move(r["x"] + 10, r["y"] + 10)
    pg.mouse.down()
    pg.mouse.move(r["x"] + 10 + r["width"] / 2, r["y"] + 10 + r["height"] / 2, steps=4)
    pg.mouse.up()
    pg.click("[data-a=part]")
    pg.wait_for_function("() => { const i = $('.qpic img'); return i.complete && Math.abs(i.naturalWidth - 160) < 4 && Math.abs(i.naturalHeight - 100) < 4; }", timeout=5000)
    pg.click(".qpic")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    assert _did(ctx) == ["picture"] and pg.locator(".qlook").count() == 0, "Esc closes the picture, not the window"


def test_a_step_that_needs_a_yes_is_asked_there(ctx, app):
    pg = _quick(ctx, app)
    pg.fill("#input", "check the website")
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".appr:not(.done) .btn.primary", timeout=30000)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    assert _did(ctx) == ["hide"] and pg.stops == [] and pg.locator(".appr:not(.done)").count() == 1
    for _ in range(3):
        if pg.query_selector(".appr:not(.done) .btn.primary"):
            pg.locator(".appr:not(.done) .btn.primary").first.click()
        pg.wait_for_timeout(1500)
    pg.wait_for_function("() => !cfg().busy && $('#col').innerText.includes('Website check')", timeout=30000)


@pytest.mark.parametrize("ask", ["error demo", 'TOOLS:[["no_such_tool", {}], ["no_such_tool", {}], ["read_document", {"path": 5}]]'])
def test_a_weak_model_does_not_leave_it_hanging(ctx, app, ask):
    pg = _quick(ctx, app)
    pg.fill("#input", ask)
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => cfg().busy", timeout=20000)
    pg.wait_for_function("() => !cfg().busy", timeout=90000)
    assert pg.is_visible("#sendBtn") and pg.is_visible("#qOpen") and not pg.locator("#stopBtn").count() and not pg.errors


def test_what_belongs_to_the_main_window_opens_there(ctx, app):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    pg.fill("#input", "still writing")
    pg.evaluate("() => openSettings('appearance')")
    main.wait_for_selector("#qkRow", timeout=8000)
    assert _did(ctx) == ["open"] and pg.input_value("#input") == "still writing" and not pg.query_selector(".modal")


def test_before_the_app_is_set_up_it_says_so(ctx, app):
    pg = _quick(ctx, app)
    pg.evaluate("() => { S.settings.ready = false; }")
    pg.fill("#input", "hello")
    pg.keyboard.press("Enter")
    _says(pg, "quick.setup_first")
    assert not pg.query_selector("#onb") and pg.input_value("#input") == "hello"


def test_a_chat_handed_over_while_it_works_goes_on_there_and_the_next_one_is_its_own(ctx, app):
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    pg.fill("#input", "count slowly")
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => S.cur && cfg().busy", timeout=20000)
    first = pg.evaluate("() => S.cur.id")
    pg.fill("#input", "\u0648\u0628\u0639\u062f \u0630\u0644\u0643")
    pg.click("#qOpen")
    _ask(pg, "Say hello, second chat")
    main.wait_for_function("id => S.cur?.id === id && !cfg().busy && $('#col [data-ra=copy]')", arg=first, timeout=60000)
    assert main.input_value("#input") == "\u0648\u0628\u0639\u062f \u0630\u0644\u0643" and pg.evaluate("() => S.cur.id") != first
    assert pg.stops == [] and "second chat" not in main.inner_text("#col") and not main.errors and not pg.errors


def test_closing_the_window_while_it_listens_ends_the_listening_and_keeps_the_words(ctx, app, old_arabic):
    """The microphone came from another change: a window that was put away went on listening, and another language chosen
    meanwhile threw the recording away."""
    held = []
    ctx.route("**/api/speech**", lambda r: held.append(r) if "/transcribe" in r.request.url else r.fulfill(json={"ok": True}))
    ctx.add_init_script("""navigator.mediaDevices.getUserMedia = async () => {
      const a = new AudioContext(), d = a.createMediaStreamDestination(), o = a.createOscillator(); o.connect(d); o.start();
      window.mic = d.stream; return d.stream; };""")
    main = _main(ctx, app)
    pg = _quick(ctx, app)
    pg.fill("#input", "Please")
    pg.click("#micBtn")
    pg.wait_for_function("() => MIC.run?.state === 'listening'", timeout=8000)
    pg.wait_for_timeout(700)
    pg.evaluate("() => { window.stay = 1; }")
    pg.click("#qClose")
    pg.wait_for_function("() => window.mic.getTracks().every(t => t.readyState === 'ended')", timeout=5000)
    assert _did(ctx)[-1] == "hide"
    old_arabic(main)
    _eyes(pg, False)
    pg.wait_for_timeout(4500)
    assert pg.evaluate("() => window.stay") == 1 and len(held) == 1, "the page loaded again and the recording was lost"
    held[0].fulfill(json={"text": "send the report"})
    _in(pg, "en")
    _holds(pg, None, "Please send the report", [])
    assert not pg.errors


def test_put_away_by_the_key_without_a_word_to_the_page_the_microphone_is_closed_too(ctx, app):
    """The key hides the window from outside. Where the page is not told (document.hidden stays false) it went on listening."""
    ctx.route("**/api/speech**", lambda r: r.fulfill(json={"text": "", "ok": True}))
    ctx.add_init_script("""navigator.mediaDevices.getUserMedia = async () => {
      const a = new AudioContext(), d = a.createMediaStreamDestination(), o = a.createOscillator(); o.connect(d); o.start();
      window.mic = d.stream; return d.stream; };""")
    pg = _quick(ctx, app)
    away = []
    pg.route("**/api/quick", lambda r: r.fulfill(json={"can": True, "on": True, "keys": "", "told": True, "shown": not away})
             if r.request.method == "GET" else r.fallback())
    pg.click("#micBtn")
    pg.wait_for_function("() => MIC.run?.state === 'listening'", timeout=8000)
    pg.evaluate("() => { document.hasFocus = () => false; }")
    pg.wait_for_timeout(2500)
    assert pg.evaluate("() => MIC.run?.state") == "listening", "another app in front is no reason to stop"
    away.append(1)
    pg.wait_for_function("() => window.mic.getTracks().every(t => t.readyState === 'ended')", timeout=5000)
