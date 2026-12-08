"""Audit of 0.0.23 (UX items), in the real app in Chromium: the composer's tooltips (U3, U5), the "Jump to latest" band
(N6), one warning for an all-failed turn (U2), a skill whose front matter is broken (N8), model names (N3), the
balance after the key check (U4) and an echoed meshpool note (N5). No model is called. Skipped without Chromium."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _fake_chat, _launch, _port, _wait  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("audit023")
    home, mh, work = tmp / "home", tmp / "mh", tmp / "work"
    for d in (home, mh, work):
        d.mkdir()
    for name, text in (("good-skill", "---\nname: good-skill\ndescription: Works.\n---\nDo it.\n"),
                       ("broken-skill", "---\nname: broken-skill\n  bad: : indent\n---\nbody\n"),
                       ("half-skill", "---\nname: half-skill\ndescription: [unclosed\n---\nbody\n")):
        (mh / "skills" / name).mkdir(parents=True)
        (mh / "skills" / name / "SKILL.md").write_text(text)
    port = _port()
    (mh / "meshpool.config").write_text("MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:9/v1\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
    env.update(HOME=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(REPO / "app"), PYTHONUTF8="1", MH_CLARITY="0",
               MH_SLOTS_DIR=str(tmp / "slots"), MH_UI_OPEN_PAGE="1")
    env.pop("MESHPOOL_CONFIG", None)
    log = open(tmp / "ui.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(port)],
                         cwd=str(REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        _wait(base + "/")
        yield {"base": base, "work": str(work), "mh": mh}
    finally:
        p.kill()
        p.wait(10)
        log.close()


@pytest.fixture()
def page(app):
    with sync_api.sync_playwright() as pw:
        b = _launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        pg.set_default_timeout(15000)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_permsAsked', '1'); "
                           "localStorage.removeItem('mp_last_chat'); } catch (e) {}")
        pg.goto(app["base"] + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.wait_for_function("() => typeof S === 'object' && S.settings && S.settings.ready !== undefined", timeout=30000)
        pg.errors = errors
        yield pg
        b.close()


def _tip(page) -> str:
    page.wait_for_function("() => document.querySelector('.tip.on')", timeout=3000)
    return page.evaluate("() => document.querySelector('.tip.on').textContent")


# ---------------------------------------------------------------------------------------------------------------- U3
def test_every_composer_button_names_itself_on_hover_and_on_keyboard_focus(page):
    """U3: the composer's icon buttons had only an aria-label. Each one shows its name in a tooltip, by mouse and by
    keyboard, and the tooltip is fully inside the window."""
    page.evaluate("() => { S.mode = 'code'; syncMode?.(); newThread(); }")      # Code's composer has the access chip
    page.wait_for_selector("#aPill")
    ids = page.evaluate("""() => [...document.querySelectorAll('#cbar button, #selrow button')]
        .filter(b => b.offsetParent && !b.disabled).map(b => b.id).filter(Boolean)""")
    assert {"attBtn", "sendBtn", "mPill", "aPill"} <= set(ids), ids
    no_tip = page.evaluate("""() => [...document.querySelectorAll('#cbar button, #selrow button')]
        .filter(b => b.offsetParent && !(b.dataset.tip || '').trim()).map(b => b.id || b.className)""")
    assert no_tip == [], no_tip
    for bid in ids:
        page.mouse.move(5, 5)
        page.hover("#" + bid)
        want = page.evaluate("id => document.getElementById(id).dataset.tip", bid)
        assert _tip(page).startswith(want), bid
        box = page.evaluate("() => { const r = document.querySelector('.tip.on').getBoundingClientRect(); return [r.left, r.right, innerWidth]; }")
        assert box[0] >= 0 and box[1] <= box[2], (bid, box)
    page.mouse.move(5, 5)
    page.focus("#input")
    seen = {}
    for _ in range(40):                                    # Tab through the composer as a keyboard user does
        page.keyboard.press("Tab")
        bid = page.evaluate("() => document.activeElement && document.activeElement.id")
        if bid in ids and bid not in seen:
            seen[bid] = _tip(page)
        if set(seen) >= {"attBtn", "mPill", "aPill"}:
            break
    assert set(seen) >= {"attBtn", "mPill", "aPill"}, seen
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------------------- U5
def test_full_access_says_what_it_allows(page):
    """U5: the amber "Full access" chip gave no hint of what it lets the agent do."""
    page.evaluate("() => { S.mode = 'code'; syncMode?.(); newThread(); }")      # the chip stays on Code's composer
    page.evaluate("() => { setMode('auto'); renderBar(); }")
    tip = page.evaluate("() => document.querySelector('#aPill').dataset.tip")
    assert tip.startswith("Works on its own: keeps going until done"), tip
    assert "before a delete it can't undo" in tip and len(tip) < 100 and "—" not in tip
    page.hover("#aPill")
    assert _tip(page).startswith("Works on its own: keeps going"), "no tooltip"
    assert page.evaluate("() => document.querySelector('.tip.on').getBoundingClientRect().height") < 60   # two lines at most
    page.evaluate("() => { setMode('ask'); renderBar(); }")
    assert page.evaluate("() => document.querySelector('#aPill').dataset.tip").startswith("Asks before changes: checks with you")


# ---------------------------------------------------------------------------------------------------------------- N6
def test_jump_to_latest_sits_on_a_clear_band_not_on_the_text(page):
    """N6: the pill was drawn straight over a list item of the reply. While it shows, the transcript fades out under it."""
    _fake_chat(page, "t-jump")
    page.evaluate("""() => { const evs = [{type: 'user', text: 'long', i: 0}];
        for (let k = 1; k < 40; k++) evs.push({type: 'assistant', text: '- item ' + k + ' with a few words of text', i: k});
        evs.forEach(applyEv); S.cur.ready = true; const c = document.querySelector('#conv'); c.dispatchEvent(new WheelEvent('wheel', {deltaY: -1})); c.scrollTop = 0; c.dispatchEvent(new Event('scroll')); }""")
    page.wait_for_function("() => !document.querySelector('.jumpdown').hidden")
    got = page.evaluate("""() => { const jd = document.querySelector('.jumpdown'), w = jd.parentElement, st = getComputedStyle(w, '::before');
        const r = jd.getBoundingClientRect(), wr = w.getBoundingClientRect();
        return {on: w.classList.contains('jd-on'), bg: st.backgroundImage, h: parseFloat(st.height), content: st.content,
                pillTop: r.top, bandTop: wr.top - parseFloat(st.height), pad: parseFloat(getComputedStyle(jd).paddingTop)}; }""")
    assert got["on"] and got["content"] != "none" and "gradient" in got["bg"], got
    assert got["bandTop"] <= got["pillTop"] - 4, got                  # the band reaches above the pill
    assert got["pad"] >= 6, got
    page.evaluate("() => document.querySelector('.jumpdown').click()")
    page.wait_for_function("() => !document.querySelector('.composer-wrap').classList.contains('jd-on')")
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------------------- U2
def test_an_all_failed_turn_says_so_once(page):
    """U2: "2 steps, none worked", "None of the steps worked" and "Checked · none of the steps worked" said one thing
    three times. One warning on the answer, and the steps open."""
    _fake_chat(page, "t-allbad")
    got = page.evaluate("""() => {
        [{type: 'user', text: 'make hello.py and run it', i: 0},
         {type: 'tool_start', id: 'a', name: 'write', summary: 'hello.py', i: 1},
         {type: 'tool_end', id: 'a', ok: false, output: "ERROR: unknown tool 'write'", i: 2},
         {type: 'tool_start', id: 'b', name: 'bash', summary: 'python hello.py', i: 3},
         {type: 'tool_end', id: 'b', ok: false, output: "ERROR: unknown tool 'bash'", i: 4},
         {type: 'assistant', text: 'I created hello.py and ran it.', i: 5},
         {type: 'turn_end', i: 6},
         {type: 'steps_failed', n: 2, text: 'None of the steps worked', summary: 'All 2 steps in this turn failed.', i: 7},
         {type: 'checks_line', warn: true, text: 'Checked · none of the steps worked', summary: 'x', items: [], i: 8}].forEach(applyEv);
        const txt = document.querySelector('#col').innerText;
        return {n: (txt.match(/none (of the steps )?worked/gi) || []).length, open: document.querySelector('#col .work').open,
                failed: [...document.querySelectorAll('#col .tool .st.bad')].length}; }""")
    assert got == {"n": 1, "open": True, "failed": 2}, got
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------------------- N8
def test_a_skill_with_broken_front_matter_is_named_in_settings(page):
    """N8: a skill whose YAML is broken was never mentioned. One that cannot be read and one read line by line are
    both named in Settings, Skills."""
    v = json.loads(urllib.request.urlopen(page.url.split("#")[0].rstrip("/") + "/api/skills").read() if False else b"{}")
    v = page.evaluate("() => api('/api/skills')")
    names = {p["name"]: p.get("loaded") for p in v["problems"]}
    assert names == {"broken-skill": False, "half-skill": True}, v["problems"]
    assert "half-skill" in {s["id"] for s in v["skills"]} and "broken-skill" not in {s["id"] for s in v["skills"]}
    page.evaluate("() => openSettings('skills')")
    page.wait_for_function("() => document.querySelector('#skBad') && !document.querySelector('#skBad').hidden")
    txt = page.evaluate("() => document.querySelector('#skBad').textContent")
    assert "1 skill could not be read: broken-skill." in txt, txt
    assert "1 skill has front matter that is not valid YAML: half-skill." in txt, txt
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------------------------------------- N3
def test_the_model_chip_and_menus_use_the_gateway_models_display_names(page):
    """N3: meshpool's gateway gives name == id; the chip said "Meshpool Fast" and the list "gpt-6.1-terra"."""
    got = page.evaluate("""() => { S.models = Object.assign({}, S.models || {}, {models: [
            {id: 'meshpool-fast', name: 'meshpool fast', display: 'meshpool fast', provider: 'Other'},
            {id: 'gpt-6.1-terra', name: 'GPT 6.1 Terra', display: 'GPT 6.1 Terra', provider: 'OpenAI'}], default: 'gpt-6.1-terra'});
        S.draft.model = 'meshpool-fast'; renderBar(); return {chip: document.querySelector('#mPill .lbl').textContent, terra: modelName('gpt-6.1-terra'),
            bare: modelName('meshpool-balanced'), ds: modelName('deepseek-v4.1-flash')}; }""")
    assert got == {"chip": "meshpool fast", "terra": "GPT 6.1 Terra", "bare": "meshpool balanced",
                   "ds": "DeepSeek V4.1 Flash"}, got


def test_usage_shows_saved_vs_list_only_when_there_is_a_saving(page):
    """U6: the Usage page shows what the calls cost less than at the labs' list prices, a loss when they cost more
    (M10), and nothing when the list price is not known or the difference is zero."""
    def draw(saved):
        page.route("**/api/usage", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"total": {"in": 1000, "cached": 0, "out": 100, "calls": 2, "cost": 0.01, "unpriced_calls": 0,
                       "unreported_calls": 0, "saved": saved, "list_calls": 1}, "by_model": {}, "by_source": {},
             "threads": [], "gateway": []})))
        page.evaluate("() => openSettings('usage')")
        page.wait_for_function("() => document.querySelector('.statgrid')")
        out = page.evaluate("() => document.querySelector('#usSaved')?.innerText || ''")
        page.unroute("**/api/usage")
        page.evaluate("() => closeSettings()")
        return out
    assert "Saved vs provider list" in draw(0.25) and "$0.25" in draw(0.25)
    assert draw(0) == ""                                              # nothing saved, nothing lost: no line
    lost = draw(-0.1)                                                 # M10: a loss is shown, not dropped
    assert "More than provider list" in lost and "$0.10" in lost


# ---------------------------------------------------------------------------------------------------------------- U4
def test_after_the_key_check_onboarding_says_what_the_key_has_spent(page):
    """U4: onboarding said nothing about credit. It now says what the gateway reported, and where to add credit when
    the key has none left."""
    page.evaluate("() => { localStorage.removeItem('mp_onbDone'); showOnboarding(); }")
    page.route("**/api/onboard", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"ok": True, "base_url": "", "spend": {"spent": 33.6471, "budget": None}})))
    page.fill("#oKey", "mp-test-key")
    page.click("#oGo")
    # Onboarding is one step (polish 2026-12): the line shows as a note on the home screen once the key is accepted.
    page.wait_for_function("() => (document.querySelector('#toasts')?.textContent || '').includes('Key accepted')")
    assert "Key accepted. It has spent $33.65 so far." in page.inner_text("#toasts"), page.inner_text("#toasts")
    assert page.evaluate("() => keySpendLine({spent: 10, budget: 10})").startswith("Key accepted, but it has used all of its $10.00 limit")
    page.evaluate("() => document.querySelector('#onb')?.remove()")


def test_onboarding_offers_a_top_up_link_when_the_key_has_no_credit(page):
    page.evaluate("() => { localStorage.removeItem('mp_onbDone'); showOnboarding(); }")
    page.route("**/api/onboard", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"ok": False, "detail": "llm.meshpool.ai says the account is out of credit (402).", "status": 402, "no_credit": True})))
    page.fill("#oKey", "mp-test-key")
    page.click("#oGo")
    page.wait_for_selector("#oTopUp")
    assert page.evaluate("() => document.querySelector('#oTopUp').href") == "https://meshpool.ai/auth/signin"
    page.evaluate("() => document.querySelector('#onb')?.remove()")


# ---------------------------------------------------------------------------------------------------------------- N5
def test_an_echoed_meshpool_note_is_not_shown(page):
    """N5: a model that quoted "[meshpool] Every tool call in this turn failed ..." showed it in the reply."""
    _fake_chat(page, "t-echo")
    got = page.evaluate("""() => { [{type: 'user', text: 'hi', i: 0},
        {type: 'assistant', text: 'Here is the fix.\\n\\n[Meshpool] Every tool call in this turn failed (see the errors above).\\nSay so.\\n\\nAll done.\\n\\n```\\n[meshpool] a log line\\n```', i: 1}].forEach(applyEv);
        return [...document.querySelectorAll('#col .msg-ai')].map(e => e.textContent).join('|'); }""")
    assert "Every tool call" not in got and "Here is the fix." in got and "All done." in got, got
    assert "a log line" in got, got                       # inside a code block it is the user's data


def test_a_small_swipe_up_while_a_reply_streams_is_not_pulled_back(page):
    """Owner, Dec 2026: "I need to be able to swipe away without it constantly bringing me back". A trackpad swipe comes
    in small steps; the chat followed the end while the reader was less than 80 px from it, so each streamed line
    snapped a slow swipe back. Now any move up lets go, a card that needs an answer does not pull the reader down
    (the pill says so instead), and reaching the end follows it again."""
    _fake_chat(page, "t-swipe")
    page.evaluate("""() => { const evs = [{type: 'user', text: 'long', i: 0}];
        for (let k = 1; k < 40; k++) evs.push({type: 'assistant', text: '- item ' + k + ' with a few words of text', i: k});
        evs.forEach(applyEv); S.cur.ready = true; scrollConv(true); }""")
    gap = "() => { const c = document.querySelector('#conv'); return c.scrollHeight - c.scrollTop - c.clientHeight; }"
    frames = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 50))))"
    state = ("() => { const c = document.querySelector('#conv'); return {gap: c.scrollHeight - c.scrollTop - c.clientHeight, "
             "pinned: S.pinned, settling: S.settling, top: c.scrollTop, height: c.scrollHeight, client: c.clientHeight}; }")

    def at_end(why):
        try:
            page.wait_for_function(f"() => ({gap})() < 2", timeout=10000)
        except Exception:  # noqa: BLE001 - say what the chat looked like
            raise AssertionError(f"{why}: not at the end: {page.evaluate(state)}") from None
    at_end("opened")                                                    # following the end (however slow the machine)
    box = page.locator("#conv").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -30)                                            # one small step of a swipe up
    page.wait_for_function("() => S.pinned === false")
    page.evaluate(frames)
    top = page.evaluate("() => document.querySelector('#conv').scrollTop")
    page.evaluate("""() => { for (let k = 40; k < 70; k++) applyEv({type: 'assistant', text: '- streamed line ' + k, i: k}); }""")
    page.evaluate(frames)                                               # the resize observer has run by now
    assert page.evaluate("() => S.pinned") is False
    assert abs(page.evaluate("() => document.querySelector('#conv').scrollTop") - top) < 2      # left where the reader put it
    page.evaluate("() => applyEv({type: 'approval', id: 'ap1', i: 70, title: 'Run ls', kind: 'bash', detail: 'ls'})")
    page.evaluate(frames)
    assert abs(page.evaluate("() => document.querySelector('#conv').scrollTop") - top) < 2
    assert page.evaluate("() => document.querySelector('.jumpdown').textContent") == "A question is waiting"
    page.evaluate("() => document.querySelector('.jumpdown').click()")      # back to the end: it follows again
    page.wait_for_function("() => S.pinned === true")
    page.evaluate("""() => { for (let k = 71; k < 80; k++) applyEv({type: 'assistant', text: '- more ' + k, i: k}); }""")
    at_end("after Jump to latest and more lines")
    assert page.evaluate("() => S.pinned") is True
    assert page.errors == [], page.errors
