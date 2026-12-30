"""Talking to meshpool and hearing it, in the page (swarm item G2). The server's half is test_speech_api.py.

The design these tests hold to:

- #micBtn in the message box. A click starts listening and a second click ends it; aria-pressed says which. Holding Ctrl+D
  (Cmd+D on a Mac) does the same for as long as it is held, wherever the cursor is, and the keyboard sheet names it. The key
  is known by its place (event.code), because on an Arabic keyboard D types another letter, and letting go of either key
  ends it: WebKit on a Mac sends no keyup for a letter while Cmd is down. Not Ctrl+Shift, Ctrl+Space or Alt+Space: those
  change the keyboard language or open the window's menu, and people who write Arabic use them all day.
- The words go into the message box at the cursor, beside what was typed. Nothing is ever sent by itself. They belong to
  the chat they were spoken in, also when another chat was opened meanwhile. Esc throws the recording away.
- The microphone is open only while it listens.
- When something is missing, one sentence says what: no model that hears (asked before the microphone is opened), a service
  that does not answer or refuses the key, no microphone, permission refused, the service failed, nothing heard.
- [data-ra="read"] under every reply reads it with the computer's own voices, in a voice of the reply's language, without
  the Markdown signs. A second click stops it, and so does leaving the chat. No voice: one sentence.

The microphone is Chromium's fake one (a real recorder, a beep every second). The voices are fakes that note what they are
told to say, because a test computer has none."""
from __future__ import annotations

import json
import shutil
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

WORDS = "Send the board pack to Omar by 5."
ARABIC = "أرسل ملف مجلس الإدارة إلى عمر"
FAKE_MIC = ["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]

FAKES = """(() => {
  const w = window.__sp = {mics: [], said: [], cancels: 0, voices: [["Samantha", "en-US"], ["Majed", "ar-SA"]], micError: ""};
  const md = navigator.mediaDevices, real = md.getUserMedia.bind(md);
  md.getUserMedia = async c => { w.asked = (w.asked || 0) + 1; if (w.micError) throw new DOMException("x", w.micError); const s = await real(c); w.mics.push(s); return s; };
  w.open = () => w.mics.flatMap(s => s.getTracks()).filter(t => t.readyState === "live").length;
  class Say extends EventTarget { constructor(t) { super(); this.text = t || ""; this.lang = ""; this.voice = null; this.rate = this.pitch = this.volume = 1; } }
  const tell = (u, n) => { const e = new Event(n); u["on" + n]?.(e); u.dispatchEvent(e); };
  const syn = new EventTarget(); let q = [];
  Object.assign(syn, {onvoiceschanged: null, paused: false,
    getVoices: () => w.voices.map(([name, lang]) => ({name, lang, localService: true, default: false, voiceURI: name})),
    speak: u => { q.push(u); w.said.push({text: u.text, lang: u.voice?.lang || u.lang}); setTimeout(() => tell(u, "start"), 0); },
    cancel: () => { w.cancels++; const was = q; q = []; was.forEach(u => setTimeout(() => tell(u, "end"), 0)); }, pause() {}, resume() {}});
  Object.defineProperty(syn, "speaking", {get: () => q.length > 0}); Object.defineProperty(syn, "pending", {get: () => q.length > 1});
  w.done = () => { const was = q; q = []; was.forEach(u => tell(u, "end")); };
  w.late = v => { w.voices = v; const e = new Event("voiceschanged"); syn.onvoiceschanged?.(e); syn.dispatchEvent(e); };
  Object.defineProperty(window, "speechSynthesis", {configurable: true, get: () => w.noSpeech ? undefined : syn});
  window.SpeechSynthesisUtterance = Say;
})();"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App(tmp_path_factory.mktemp("speech"), _port(), _port())
    yield a
    a.stop()


@pytest.fixture(scope="module")
def browser(app):
    with sync_api.sync_playwright() as pw:
        launch = pw.chromium.launch                      # new_page picks the browser; it gets the fake microphone here
        pw.chromium.launch = lambda **k: launch(**{**k, "args": FAKE_MIC})
        b, first = new_page(pw, app)
        first.close()
        yield b
        b.close()


def _open(b, base: str):
    pg = b.new_page(viewport={"width": 1280, "height": 860})
    pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
    pg.add_init_script(FAKES)
    pg.goto(base + "/")
    pg.wait_for_selector("#newThread", timeout=30000)
    pg.wait_for_timeout(600)
    return pg


@pytest.fixture
def page(app, browser):
    """A new page whose server hears WORDS. page.sent: the recordings it was given; page.heard and page.can change the answers."""
    pg = _open(browser, app.base)
    pg.sent, pg.held, pg.can, pg.heard, pg.hold = [], [], {"ok": True}, (200, {"text": WORDS}), False

    def answer(route):
        if "/transcribe" not in route.request.url:
            return route.fulfill(json=pg.can)
        pg.sent.append(route.request.post_data_buffer or b"")
        if pg.hold:
            return pg.held.append(route)
        return route.fulfill(status=pg.heard[0], json=pg.heard[1])
    pg.route("**/api/speech**", answer)
    yield pg
    pg.close()


def _mic(pg):
    if not pg.query_selector("#micBtn"):
        pytest.fail("the message box has no microphone button: " + str(pg.evaluate("() => $$('#cbar button').map(b => b.id)")))
    return pg.locator("#micBtn")


def _listening(pg, on: bool):
    pg.wait_for_function("on => ($('#micBtn')?.getAttribute('aria-pressed') === 'true') === on", arg=on, timeout=8000)


def _talk(pg):
    _mic(pg).click()
    _listening(pg, True)
    pg.wait_for_timeout(700)
    _mic(pg).click()
    _listening(pg, False)


def _box(pg, text: str):
    pg.wait_for_function("t => $('#input').value === t", arg=text, timeout=8000)


def _says(pg, key: str):
    """The sentence of this key is on the page, and it is a sentence: T() answers the key itself when there is none."""
    said = pg.evaluate("k => T(k)", key)
    assert said != key, f"no words for {key}"
    pg.wait_for_function("s => document.body.innerText.includes(s)", arg=said.split("{")[0].strip(), timeout=8000)


def _ask(pg, text: str):
    pg.fill("#input", text)
    pg.click("#sendBtn")
    pg.wait_for_selector("[data-ra=copy]", state="attached", timeout=60000)
    pg.wait_for_function("() => !cfg().busy", timeout=30000)


def _reader(pg):
    if not pg.query_selector("[data-ra=read]"):
        pytest.fail("the reply has no button to read it aloud: " + str(pg.evaluate("() => $$('[data-ra]').map(b => b.dataset.ra)")))
    return pg.locator("[data-ra=read]").last


# ------------------------------------------------------------------------------------------------- talking
def test_the_words_are_in_the_box_before_anything_is_sent(page):
    _talk(page)
    _box(page, WORDS)
    assert len(page.sent) == 1 and len(page.sent[0]) > 1000, [len(x) for x in page.sent]
    assert page.evaluate("() => $$('.msg-user').length") == 0, "it was sent by itself"
    assert page.evaluate("() => __sp.open()") == 0, "the microphone is still open"
    assert page.evaluate("() => sessionStorage.getItem(draftKey())") == WORDS      # kept like typed words


def test_words_go_in_at_the_cursor_and_keep_what_was_typed(page):
    page.fill("#input", "Dear team, thanks.")
    page.evaluate("() => $('#input').setSelectionRange(11, 11)")
    _talk(page)
    _box(page, f"Dear team, {WORDS} thanks.")


def test_arabic_words_stay_arabic_and_read_right_to_left(page):
    page.heard = (200, {"text": ARABIC})
    _talk(page)
    _box(page, ARABIC)
    assert page.evaluate("() => getComputedStyle($('#input')).direction") == "rtl"


@pytest.mark.parametrize("key, first_up", [("d", "KeyD"), ("d", "Control"), ("ي", "KeyD")])
def test_holding_the_key_listens_until_either_key_is_let_go(page, key, first_up):
    """The Mac's WebKit never tells of the letter let go while Cmd is down; on an Arabic keyboard the D key says ي."""
    _mic(page)
    send = """([t, code, key, ctrl]) => ($('#input')).dispatchEvent(new KeyboardEvent(t, {code, key, ctrlKey: ctrl, bubbles: true, cancelable: true}))"""
    page.focus("#input")
    page.evaluate(send, ["keydown", "ControlLeft", "Control", True])
    page.evaluate(send, ["keydown", "KeyD", key, True])
    _listening(page, True)
    page.evaluate(send, ["keydown", "KeyD", key, True])             # the keyboard repeats a held key
    page.wait_for_timeout(700)
    page.evaluate(send, ["keyup", *(("KeyD", key, True) if first_up == "KeyD" else ("ControlLeft", "Control", False))])
    _listening(page, False)
    _box(page, WORDS)
    assert len(page.sent) == 1 and page.evaluate("() => __sp.asked") == 1


def test_the_button_and_the_keyboard_sheet_name_the_key(page):
    _mic(page)
    hold = page.evaluate("() => T('speech.hold')")
    assert hold != "speech.hold" and hold in page.evaluate("() => { const d = document.createElement('div'); d.innerHTML = keysHTML(); return d.textContent; }")
    assert page.get_attribute("#micBtn", "data-kbd") == page.evaluate("() => MOD + 'D'")
    assert page.get_attribute("#micBtn", "aria-label") == page.evaluate("() => T('speech.talk')") != "speech.talk"


def test_esc_throws_the_recording_away(page):
    page.fill("#input", "draft")
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(500)
    page.keyboard.press("Escape")
    _listening(page, False)
    page.wait_for_timeout(500)
    assert page.sent == [] and page.input_value("#input") == "draft" and page.evaluate("() => __sp.open()") == 0


def test_words_go_to_the_chat_they_were_spoken_in(page):
    _ask(page, "first chat")
    first = page.evaluate("() => S.cur.id")
    page.hold = True
    _talk(page)
    page.wait_for_function("() => true")
    for _ in range(40):
        if page.held:
            break
        page.wait_for_timeout(100)
    page.evaluate("() => { newThread(); }")
    page.wait_for_function("() => !S.cur")
    page.fill("#input", "something else")
    page.held[0].fulfill(json={"text": WORDS})
    page.wait_for_timeout(800)
    assert page.input_value("#input") == "something else", "words of another chat went into this one"
    page.evaluate("id => { openThread(id); }", first)
    _box(page, WORDS)


def test_send_while_it_listens_brings_the_words_first(page):
    """Enter with the microphone open must not send half of the message, nor leave the microphone open behind it."""
    page.fill("#input", "Hello.")
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(600)
    page.focus("#input")
    page.keyboard.press("Enter")
    _box(page, f"Hello. {WORDS}")
    assert page.evaluate("() => $$('.msg-user').length") == 0 and page.evaluate("() => __sp.open()") == 0
    assert page.evaluate("() => document.activeElement.id") == "input"      # Enter sends it now
    page.keyboard.press("Control+z")
    assert page.input_value("#input") == "Hello."


def test_by_keyboard_alone_and_the_focus_stays(page):
    """The button keeps the focus while it listens, also when a run starts and ends meanwhile; then the box has it."""
    page.focus("#micBtn")
    page.keyboard.press("Space")
    _listening(page, True)
    page.evaluate("() => { const was = cfg; cfg = () => ({...was(), busy: true}); renderBar(); cfg = was; renderBar(); }")
    page.wait_for_timeout(1100)
    assert page.evaluate("() => document.activeElement.id") == "micBtn" and page.inner_text("#micSay b") != "0:00"
    page.keyboard.press("Space")
    _box(page, WORDS)
    assert page.evaluate("() => document.activeElement.id") == "input"


def test_leaving_the_chat_closes_the_microphone_and_keeps_the_words(page):
    _ask(page, "first chat")
    first = page.evaluate("() => S.cur.id")
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(600)
    page.evaluate("() => { goPage('plugins'); }")
    page.wait_for_function("() => __sp.open() === 0")
    _says(page, "speech.kept")
    page.locator("#toasts .tact").last.click()
    _box(page, WORDS)
    assert page.evaluate("() => S.cur.id") == first


def test_a_failed_try_can_be_tried_again_without_speaking_again(page):
    page.heard = (502, {"error": "x"})
    _talk(page)
    _says(page, "speech.failed")
    page.heard = (200, {"text": WORDS})
    page.locator("#toasts .tact").click()
    _box(page, WORDS)
    assert len(page.sent) == 2 and page.sent[0] == page.sent[1] and page.evaluate("() => __sp.asked") == 1


def _each_its_own(pg):
    """The service is down until pg.up; then every recording has words of its own: "recording 1", "recording 2". The page
    numbers them: on a busy computer two short ones can hold the same bytes, or none."""
    pg.up = False
    pg.evaluate("""() => { const was = window.fetch, all = [];
        window.fetch = (u, o = {}) => { if (!(o.body instanceof Blob)) return was(u, o);
            if (!all.includes(o.body)) all.push(o.body);
            return was(u, {...o, headers: {...o.headers, "X-Recording": String(all.indexOf(o.body) + 1)}}); }; }""")

    def answer(route):
        if "/transcribe" not in route.request.url:
            return route.fulfill(json=pg.can)
        n = route.request.headers["x-recording"]
        return route.fulfill(json={"text": f"recording {n}"}) if pg.up else route.fulfill(status=502, json={"error": "x"})
    pg.route("**/api/speech**", answer)


def _failed(pg, n: int):
    """The one note is there and holds n recordings."""
    pg.wait_for_function("([s, n]) => { const t = $$('#toasts .toast').filter(x => x.innerText.includes(s)); return t.length === 1 && t[0]._mic?.length === n; }",
                         arg=[pg.evaluate("() => T('speech.failed')"), n], timeout=8000)


@pytest.mark.parametrize("sound", ["as recorded", "none"])
def test_two_recordings_that_fail_are_both_brought_back_in_order(page, sound):
    """The second one was thrown away: a toast with the words of one still showing is not shown, and it had the recording."""
    _each_its_own(page)
    if sound == "none":                             # a busy computer: the recorder ends before it has written anything
        page.evaluate("() => { const was = window.Blob; window.Blob = class extends was { constructor(b, o) { super(/^audio/.test(o?.type) ? [] : b, o); } }; }")
    _talk(page)
    _failed(page, 1)
    _talk(page)
    _failed(page, 2)
    page.locator("#toasts .tact").click()           # still down: both are kept
    _failed(page, 2)
    page.up = True
    page.locator("#toasts .tact").click()
    _box(page, "recording 1 recording 2")
    assert page.locator("#toasts .tact").count() == 0 and page.evaluate("() => __sp.asked") == 2


def _note_stays(pg):
    """Longer than the note's time goes by, and the note with its recording is still there."""
    pg.wait_for_timeout(pg.evaluate("() => MIC.stay") + 800)
    _failed(pg, 1)


def test_a_second_recording_longer_than_the_note_does_not_lose_the_first(page):
    """In real time. The note went after 20 seconds while the person was still talking, and the first recording with it."""
    _each_its_own(page)
    _talk(page)
    _failed(page, 1)
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(21000)
    _mic(page).click()
    _failed(page, 2)
    page.up = True
    page.locator("#toasts .tact").click()
    _box(page, "recording 1 recording 2")


def test_a_service_that_is_slow_to_fail_does_not_lose_the_first(page):
    """A service that is down is asked three times, for 18 seconds: longer than the note had left."""
    page.evaluate("() => { MIC.stay = 1200; }")
    page.heard = (502, {"error": "x"})
    _talk(page)
    _failed(page, 1)
    page.hold = True
    _talk(page)
    _note_stays(page)
    page.evaluate("() => { newThread(); }")              # also when the chat is left meanwhile
    _note_stays(page)
    page.held[0].fulfill(status=502, json={"error": "x"})
    _failed(page, 2)


@pytest.mark.parametrize("end", ["words", "nothing heard", "esc", "no microphone"])
def test_a_lost_recording_can_be_tried_again_however_the_next_one_ends(page, end):
    """And when nobody wants it, it is gone when its note goes: nothing is kept."""
    page.evaluate("() => { MIC.stay = 1500; }")
    page.heard = (502, {"error": "x"})
    _talk(page)
    _failed(page, 1)
    page.heard = (200, {"text": "" if end == "nothing heard" else "next"})
    if end == "no microphone":
        page.evaluate("""() => { const md = navigator.mediaDevices, was = md.getUserMedia; __sp.micError = "NotFoundError";
            md.getUserMedia = async c => { await new Promise(r => setTimeout(r, 2800)); return was(c); }; }""")
        _mic(page).click()
        _note_stays(page)
        _says(page, "speech.no_mic")
    else:
        _mic(page).click()
        _listening(page, True)
        _note_stays(page)
        if end == "esc":
            page.keyboard.press("Escape")
        else:
            _mic(page).click()
        page.wait_for_function("() => !MIC.run")
    _failed(page, 1)
    page.wait_for_function("() => !$$('#toasts .toast').some(t => t._mic) && !MIC.lost.length", timeout=5000)
    assert page.input_value("#input") == ("next" if end == "words" else "")


def test_a_recording_is_sent_for_the_chat_it_was_made_in(page):
    """Its cost and its limit are that chat's, also when another chat is open at the second try."""
    said = []
    page.on("request", lambda r: said.append(r.headers.get("x-meshpool-chat")) if "/transcribe" in r.url else None)
    page.heard = (502, {"error": "x"})
    page.evaluate("() => { MIC.run = {key: 'k', chat: 'first-chat', t0: Date.now()}; MIC.run.sound = new Blob(['x']); S.cur = {id: 'other-chat'}; micGo(MIC.run); micSend(MIC.run); }")
    _failed(page, 1)
    page.evaluate("() => { MIC.lost.push({key: 'n', chat: '', t0: Date.now(), sound: new Blob(['x'])}); micAgain(MIC.lost.splice(0)); }")
    page.wait_for_function("() => MIC.lost.length === 2", timeout=8000)
    assert said == ["first-chat", "first-chat", ""]


def test_a_long_try_again_does_not_lose_the_one_that_failed_first(page):
    """The first fails again, the second takes long and gets its words: the first is still there."""
    _each_its_own(page)
    _talk(page)
    _failed(page, 1)
    _talk(page)
    _failed(page, 2)
    page.evaluate("() => { MIC.stay = 1200; }")
    asked = []

    def answer(route):
        asked.append(route)
        if len(asked) == 1:
            route.fulfill(status=502, json={"error": "x"})
    page.route("**/api/speech/transcribe", answer)
    page.locator("#toasts .tact").click()
    _note_stays(page)
    asked[1].fulfill(json={"text": "second"})
    _box(page, "second")
    _failed(page, 1)


def test_other_notes_that_push_it_out_do_not_take_the_recording(page):
    page.heard = (502, {"error": "x"})
    _talk(page)
    _failed(page, 1)
    _mic(page).click()
    _listening(page, True)
    page.evaluate("() => { for (const n of [1, 2]) toast('note ' + n, 9000, {label: 'Undo', fn: () => 0}); }")
    page.wait_for_function("() => !$$('#toasts .toast').some(t => t._mic)")
    page.keyboard.press("Escape")
    _failed(page, 1)


def test_a_lost_recording_that_is_dismissed_does_not_come_back(page):
    """With notes set to stay until they are closed."""
    page.evaluate("() => { store('popups', 'keep'); MIC.stay = 500; }")
    page.heard = (502, {"error": "x"})
    _talk(page)
    _failed(page, 1)
    _note_stays(page)
    page.locator("#toasts .toast", has_text=page.evaluate("() => T('speech.failed')")).locator(".tx").click()
    page.heard = (200, {"text": WORDS})
    _talk(page)
    _box(page, WORDS)
    assert page.evaluate("() => $$('#toasts .toast').some(t => t._mic) || MIC.lost.length > 0") is False


def test_two_recordings_that_fail_in_two_chats_go_each_to_its_own(page):
    _each_its_own(page)
    _ask(page, "first chat")
    first = page.evaluate("() => S.cur.id")
    _talk(page)
    _failed(page, 1)
    page.evaluate("() => { newThread(); }")
    page.wait_for_function("() => !S.cur")
    _talk(page)
    _failed(page, 2)
    page.up = True
    page.locator("#toasts .tact").click()
    _box(page, "recording 2")
    _says(page, "speech.kept")
    page.locator("#toasts .tact").click()
    page.wait_for_function("id => S.cur?.id === id", arg=first)
    _box(page, "recording 1")


def test_words_waiting_in_two_other_chats_can_both_be_opened(page):
    """The note about waiting words had the same fault: only the first chat could be opened from it."""
    _each_its_own(page)
    ids = []
    for n in (1, 2):
        page.evaluate("() => { newThread(); }")
        page.wait_for_function("() => !S.cur")
        _ask(page, f"chat {n}")
        ids.append(page.evaluate("() => S.cur.id"))
        _talk(page)
        _failed(page, n)
    page.evaluate("() => { newThread(); }")
    page.wait_for_function("() => !S.cur")
    page.up = True
    page.locator("#toasts .tact").click()
    page.wait_for_function("() => $$('#toasts .toast').some(t => t._mic?.length === 2)")
    for n in (2, 1):
        page.locator("#toasts .tact").click()
        page.wait_for_function("id => S.cur?.id === id", arg=ids[n - 1])
        _box(page, f"recording {n}")
    assert page.locator("#toasts .tact").count() == 0


def test_a_recording_is_kept_when_the_same_sentence_was_showing_without_one(page):
    """The app itself did not answer when the microphone was clicked: the same words, with nothing to try again."""
    _each_its_own(page)
    _mic(page)
    page.evaluate("() => { toast(T('speech.failed'), 9000); }")
    _talk(page)
    _failed(page, 1)
    page.up = True
    page.locator("#toasts .tact").click()
    _box(page, "recording 1")


def test_esc_ends_every_recording_that_is_tried_again(page):
    _each_its_own(page)
    _talk(page)
    _failed(page, 1)
    _talk(page)
    _failed(page, 2)
    asked = []
    page.route("**/api/speech/transcribe", lambda route: asked.append(route))        # it does not answer
    page.locator("#toasts .tact").click()
    page.wait_for_function("() => MIC.run?.state === 'working'")
    page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    assert len(asked) == 1 and page.evaluate("() => MIC.run") is None and page.input_value("#input") == ""
    assert page.locator("#toasts .tact").count() == 0


def test_a_short_press_of_the_key_says_how_it_works(page):
    page.focus("#input")
    page.keyboard.press("Control+d")
    page.wait_for_function("s => document.body.innerText.includes(s)", arg=page.evaluate("() => T('speech.hold_on', {key: MOD + 'D'})"))
    page.wait_for_timeout(500)
    assert page.sent == [] and page.evaluate("() => __sp.open()") == 0


def test_the_key_ends_what_a_click_started(page):
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(600)
    page.keyboard.press("Control+d")
    _box(page, WORDS)


def test_where_the_voice_goes_is_said_once(page):
    page.evaluate("() => localStorage.removeItem('mp_speech_told')")
    _mic(page).click()
    _says(page, "speech.where")
    page.keyboard.press("Escape")
    page.evaluate("() => $('#toasts').replaceChildren()")
    _talk(page)
    assert page.evaluate("() => T('speech.where')") not in page.inner_text("body")


def test_the_bar_does_not_move_while_it_listens(page):
    place = "() => ['#micBtn', '#sendBtn', '#attBtn', '#composer'].map(q => { const r = $(q).getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })"
    was = page.evaluate(place)
    _mic(page).click()
    _listening(page, True)
    page.wait_for_timeout(200)               # the button's own press effect is over
    assert page.evaluate(place) == was
    page.keyboard.press("Escape")


# ------------------------------------------------------------------------------------- what is missing is said
@pytest.mark.parametrize("reason", ["no_model", "no_ffmpeg", "no_answer", "bad_key"])
def test_no_speech_here_is_said_before_the_microphone_is_opened(page, reason):
    page.can = {"ok": False, "reason": reason}
    _mic(page).click()
    _says(page, "speech." + reason)
    assert not page.evaluate("() => __sp.asked") and page.sent == []


@pytest.mark.parametrize("error, key", [("NotAllowedError", "speech.denied"), ("NotFoundError", "speech.no_mic")])
def test_a_microphone_that_cannot_be_used_is_said(page, error, key):
    _mic(page)
    page.evaluate("e => { __sp.micError = e; }", error)
    _mic(page).click()
    _says(page, key)
    _listening(page, False)


def test_a_window_with_no_microphone_support_says_so(page):
    _mic(page)
    page.evaluate("() => Object.defineProperty(navigator, 'mediaDevices', {value: undefined, configurable: true})")
    _mic(page).click()
    _says(page, "speech.no_mic")


@pytest.mark.parametrize("answer, key", [((502, {"error": "x"}), "speech.failed"), ((200, {"text": ""}), "speech.nothing_heard")])
def test_no_words_is_said_and_the_draft_stays(page, answer, key):
    page.heard = answer
    page.fill("#input", "draft")
    _talk(page)
    _says(page, key)
    assert page.input_value("#input") == "draft"


# ------------------------------------------------------------------------------------------- reading aloud
def test_a_reply_is_read_without_its_markdown_and_a_second_click_stops(page):
    _ask(page, "markdown demo")
    b = _reader(page)
    assert b.get_attribute("aria-label") == page.evaluate("() => T('speech.read')") != "speech.read"
    b.click()
    page.wait_for_function("() => __sp.said.length")
    said = page.evaluate("() => __sp.said")
    text = " ".join(s["text"] for s in said)
    assert "Revenue grew 12% to $4.2M" in text and "North" in text, text
    assert not [m for m in ("**", "|", "###", "`", "---", "def growth") if m in text], text      # code is not read out
    assert all(s["lang"].startswith("en") for s in said), said
    assert b.get_attribute("aria-pressed") == "true"
    was = page.evaluate("() => __sp.cancels")
    b.click()
    page.wait_for_function("n => __sp.cancels > n && $$('[data-ra=read]').pop().getAttribute('aria-pressed') !== 'true'", arg=was)


def test_an_arabic_reply_gets_an_arabic_voice(page):
    _ask(page, "arabic demo")
    _reader(page).click()
    page.wait_for_function("() => __sp.said.length")
    said = page.evaluate("() => __sp.said")
    assert all(s["lang"].startswith("ar") for s in said) and "الإيرادات زادت 12%" in " ".join(s["text"] for s in said), said


def test_leaving_the_chat_stops_the_voice(page):
    _ask(page, "markdown demo")
    _reader(page).click()
    page.wait_for_function("() => __sp.said.length")
    page.evaluate("() => { newThread(); }")
    page.wait_for_function("() => !speechSynthesis.speaking", timeout=5000)


def test_the_button_goes_back_when_the_reading_ends(page):
    _ask(page, "arabic demo")
    _reader(page).click()
    page.wait_for_function("() => __sp.said.length && $('[data-ra=read]').getAttribute('aria-pressed') === 'true'")
    page.wait_for_function("() => { __sp.done(); return $('[data-ra=read]').getAttribute('aria-pressed') !== 'true'; }")


@pytest.mark.parametrize("have", ["none", "english only", "no speech"])
def test_a_computer_without_a_voice_for_the_reply_says_so(page, have):
    _ask(page, "arabic demo")
    b = _reader(page)
    page.evaluate("h => { __sp.voices = h === 'none' ? [] : [['Samantha', 'en-US']]; __sp.noSpeech = h === 'no speech'; }", have)
    b.click()
    _says(page, "speech.no_voice")
    assert b.get_attribute("aria-pressed") != "true"


def test_voices_that_load_late_are_waited_for(page):
    """Chromium and WebView2 answer an empty list first and fire voiceschanged when they have the voices."""
    _ask(page, "arabic demo")
    b = _reader(page)
    page.evaluate("() => { __sp.voices = []; setTimeout(() => __sp.late([['Majed', 'ar-SA']]), 300); }")
    b.click()
    page.wait_for_function("() => __sp.said.length", timeout=5000)
    assert page.evaluate("() => __sp.said[0].lang") == "ar-SA"


def test_a_voice_of_a_web_service_is_not_used(page):
    """A browser may list voices that send the text to their maker: a reply does not leave the computer to be read."""
    _ask(page, "arabic demo")
    page.evaluate("() => { const all = speechSynthesis.getVoices; speechSynthesis.getVoices = () => all().map(v => ({...v, localService: false})); }")
    _reader(page).click()
    _says(page, "speech.no_voice")
    assert page.evaluate("() => __sp.said") == []


# --------------------------------------------------------------------------------------------- the whole way
class _Service(BaseHTTPRequestHandler):
    """A model service with a speech model: what it is sent is kept in `got`."""
    got: list = []
    models = 200                             # the status its model list is answered with

    def log_message(self, *a):
        pass

    def _send(self, data: bytes, kind: str):
        self.send_response(self.models if self.command == "GET" else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(json.dumps({"object": "list", "data": [{"id": "whisper-1"}, {"id": "deepseek-v4-flash"}]}).encode(), "application/json")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.got.append((self.path, body))
        self._send(ARABIC.encode("utf-8") if self.path.endswith("/audio/transcriptions") else b"{}", "text/plain; charset=utf-8")


@pytest.fixture
def whole(tmp_path: Path, browser):
    """A page of an app whose model service is _Service, with nothing faked between."""
    _Service.got.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Service)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
    app = App(tmp_path, _port(), None, base_url=url, extra_env={"MESHPOOL_BASE_URL": url})   # conftest.py leaves a dead address in the environment
    try:
        pg = _open(browser, app.base)
        yield pg
        pg.close()
    finally:
        _Service.models = 200
        app.stop()
        srv.shutdown()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_from_the_microphone_to_the_box_with_nothing_faked_between(whole):
    _talk(whole)
    _box(whole, ARABIC)
    sound = [b for p, b in _Service.got if p.endswith("/audio/transcriptions")]
    assert len(sound) == 1 and b"piece.mp3" in sound[0] and len(sound[0]) > 1500


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_service_that_was_down_for_a_moment_hears_at_the_next_try(whole):
    """It was said to have no speech model, and for ten minutes the microphone went on saying so."""
    _Service.models = 503
    _mic(whole).click()
    _says(whole, "speech.no_answer")
    assert not whole.evaluate("() => __sp.asked"), "the microphone was opened for nothing"
    _Service.models = 200
    whole.locator("#toasts .tact").click()
    _listening(whole, True)
    whole.wait_for_timeout(700)
    _mic(whole).click()
    _box(whole, ARABIC)
