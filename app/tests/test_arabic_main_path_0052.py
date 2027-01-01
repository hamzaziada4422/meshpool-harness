"""The words on the main path in Arabic (0.0.52): the modes, the bar above a chat, a reply with its files, the cost line,
the usual errors, the page titles and the parts of Settings. Sign-in sends people to Settings, Permissions by its Arabic
name, so the names must be the same everywhere. Long texts inside Settings may stay English."""
from __future__ import annotations

import json
import re
import socket

import pytest

from f1_support import App, new_page, sync_api
from test_arabic_approval_0052 import UI, _ar
from tests.test_cxo_onboarding_home import choices_in_view

AR = json.loads((UI / "strings" / "ar.json").read_text(encoding="utf-8"))
ENGLISH = re.compile(r"[A-Za-z]{3,}")


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("arpath")
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": "ar"})
    (tmp / "proj").mkdir()
    (tmp / "proj" / "notes.txt").write_text("hello\n")
    app.api("/api/projects", {"action": "add", "path": str(tmp / "proj")})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        pg.proj = str(tmp / "proj")
        pg.evaluate("() => { $('#onb') && ($('#onb').hidden = true); }")
        yield pg
        b.close()
    app.stop()


@pytest.fixture(autouse=True)
def closed(page):
    page.evaluate("() => { $('.modal') && closeSettings(); }")


def _left(texts) -> list:
    """Texts with an English word in them, but names (meshpool, Excel) and what is isolated as left to right."""
    return [t for t in texts if ENGLISH.search(re.sub("\u2066[^\u2069]*\u2069|`[^`]*`|meshpool|Markdown|Office|PowerPoint|Excel|Word|Ctrl\\S*|Enter|Esc", "", t))]


def test_settings_parts_have_the_names_the_app_sends_people_to(page):
    page.evaluate("() => { openSettings('permissions'); }")
    page.wait_for_selector(".modal .mpage")
    page.wait_for_timeout(300)
    got = page.evaluate("""() => { $('#madv').open = true; const r = {nav: $$('.modal .mgrp button').map(b => b.textContent.trim()).filter(Boolean),
        tabs: $$('.subtabs button').map(b => b.textContent.trim()), title: $('#mtitle').textContent, names: Object.values(SET_NAMES)}; closeSettings(); return r; }""")
    assert got["title"] == "الإعدادات"
    assert "الأذونات" in got["tabs"] and "الأذونات والخصوصية" in got["nav"], got
    assert not _left(got["nav"] + got["tabs"] + got["names"]), got
    # every "Settings, then X" the Arabic texts send people to is a page there
    for key, text in AR.items():
        for name in re.findall(r"الإعدادات، ثم (?!اضغط|أرسل)([^،.()«»]+)", text):
            assert any(name.strip().startswith(n) for n in got["names"] + got["nav"]), (key, name)


def test_a_page_has_one_name_in_the_sidebar_and_on_the_page(page):
    side = page.evaluate("() => $('aside').textContent + ' ' + T('shell.projects') + T('shell.artifacts')")
    for name in ("projects", "artifacts", "scheduled", "plugins", "memory", "work"):
        page.evaluate("n => goPage(n)", name)
        page.wait_for_selector(".gh h1")
        h1 = page.evaluate("() => $('.gh h1').textContent")
        assert not _left([h1]), (name, h1)
        if name in ("projects", "artifacts"):
            assert h1 in side, (name, h1)
    page.evaluate("() => { newThread(); }")


def test_the_bar_the_modes_and_the_menus_are_in_arabic(page):
    page.evaluate("() => { newThread(); }")
    page.wait_for_timeout(200)
    page.fill("#input", "what is two plus two")
    page.click("#sendBtn")
    page.wait_for_selector(".turnfoot", state="attached", timeout=60000)
    page.wait_for_timeout(800)
    assert page.evaluate("() => !$('.spendt')")                              # what it cost stands in the menu; the line is in Code only
    got = page.evaluate("""() => ({bar: $$('button', $('#shareBtn').closest('header') || $('#shareBtn').parentElement.parentElement).filter(b => b.offsetParent).flatMap(b => [b.dataset.tip, b.getAttribute('aria-label')]).filter(Boolean),
        labels: ['#shareBtn', '#panelBtn'].map(s => $(s)?.textContent.trim() || ''), modes: $$('.modesw button').map(b => b.textContent.trim()),
        acts: $$('[data-ra], [data-ma]').map(b => b.dataset.tip)})""")
    got["cost"] = page.evaluate("() => { const was = S.mode; S.mode = 'code'; renderBar(); const t = $('.spendt')?.textContent || ''; S.mode = was; renderBar(); return t; }")
    assert len(got["bar"]) >= 6 and len(got["acts"]) >= 5, got              # the check below looked at something
    assert "تصدير" in got["labels"][0], got
    assert {"محادثة", "برمجة"} <= set(got["modes"]), got
    assert got["cost"].startswith("هذه المحادثة") and "اليوم" in got["cost"] and "\u2066$" in got["cost"], got
    assert not _left([x for x in got["bar"] if "what is two" not in x] + got["labels"] + got["acts"] + [got["cost"]]), got
    for open_ in ("() => $('#ttlChev').click()", "() => $('#shareBtn').click()", "() => $('#attBtn').click()", "() => threadMenu({type: 'click', currentTarget: $('#ttl')}, S.cur.id)"):
        page.evaluate(open_)
        page.wait_for_selector("#ctx .ml")
        items = page.evaluate("() => { const r = $$('#ctx .ml').map(x => x.textContent); closeCtx(); return r; }")
        assert items and not _left(items), items


def test_a_reply_that_changed_files_is_in_arabic(page):
    """The mock writes the file the message names: its steps, the files line, Undo and the Progress panel."""
    page.evaluate("d => { newThread(); S.draft.project = d; }", page.proj)
    page.wait_for_timeout(200)
    page.fill("#input", "make the file one.txt")
    page.click("#sendBtn")
    for _ in range(4):
        try:
            page.wait_for_function("() => $('.appr:not(.done) .btn.primary') || $('[data-undo]')", timeout=25000)
        except sync_api.TimeoutError:
            pytest.fail("no approval and no Undo: " + page.evaluate("() => $('#col').innerText + ' | ' + S.cur?.view?.state"))
        if page.evaluate("() => !!$('[data-undo]')"):
            break
        page.evaluate("() => $('.appr:not(.done) .btn.primary').click()")
        page.wait_for_timeout(600)
    page.evaluate("() => { togglePanel('progress', true); }")
    page.wait_for_selector("#pgSteps")
    page.wait_for_timeout(500)
    got = page.evaluate("""() => ({foot: $$('[data-diff], [data-undo]').map(b => b.textContent.trim()), steps: $$('.work .wl').map(x => x.textContent),
        heads: $$('#panel h4').map(x => x.textContent.trim()), tabs: $$('.pstrip button').map(x => x.textContent.trim()).filter(x => x !== 'Git وCI')})""")
    page.evaluate("() => { togglePanel(S.panel); }")
    assert len(got["foot"]) == 2 and got["steps"] and got["heads"] and got["tabs"], got
    assert got["foot"][1] == "تراجع", got
    assert not _left(got["foot"] + got["steps"] + got["heads"] + got["tabs"]), got


def test_the_file_cards_say_open_in_arabic(page):
    got = page.evaluate("() => ['Excel', 'PowerPoint', 'Word'].map(app => T('file.open_in', {app: ltr(app)}))")
    assert all(x.startswith("افتح في") for x in got), got
    assert "<span>Open in " not in (UI / "preview.js").read_text(encoding="utf-8")


def test_the_usual_errors_have_an_arabic_sentence():
    from meshpool_harness.core import errtext as E
    raws = ["HTTP 402: payment", "HTTP 429: slow down", "HTTP 500: x", "HTTP 404: x", "HTTP 400: x", "HTTP 401: bad key", "RuntimeError: connection refused",
            "RuntimeError: connection reset by peer", "RuntimeError: timed out", "RuntimeError: something odd"]
    said = [E.outside(r)[0] for r in raws]
    said += [E.explain(f"HTTP 0: {x}", host="api.example.invalid") for x in
             ("connection refused", "timed out", "name or service not known", "network is unreachable", "connection reset", "odd")]
    from meshpool_harness.core.usage import BudgetExceeded
    said += [str(BudgetExceeded("t", 1.0, 1.2)), str(BudgetExceeded("t", 1.0, 0.9, 0.3)), "Stopped. Send a message to continue."]
    ended = json.loads((UI / "strings" / "en.json").read_text(encoding="utf-8"))["signin.ended"]        # has a string of its own (errWords)
    said = [x for x in said if x != ended]
    for en, ar in zip(said, _ar(said, "err."), strict=True):
        assert ar, f"no Arabic for {en!r}"
        assert not _left([ar.replace("HTTPS_PROXY", "").replace("API", "").replace("VPN", "").replace("DNS", "")
                          .replace("Ollama", "").replace("LM Studio", "").replace("login", "")]), (en, ar)


def test_an_unknown_error_stays_as_written(page):
    assert page.evaluate("() => errWords('A failure nobody wrote a string for.')") == "A failure nobody wrote a string for."


@pytest.mark.parametrize("raw", [
    "HTTP 429: too many requests", "HTTP 429: too many requests [retry-after: 7200]", "HTTP 503: no healthy upstream",
    "connection problem: timed out", "HTTP 500: x"])
def test_the_line_that_ends_a_chat_on_an_error_is_in_arabic(page, tmp_path, monkeypatch, raw):
    """What meshpool's own agent really says when it gives up, with the detail for support after it. The busy line was in
    Arabic and the end of the same wait in English."""
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    ev = []
    a = core.Agent(str(tmp_path), mode="ask", emit=ev.append)
    a.interactive, a._sleep = (lambda: True), (lambda s: None)

    def post(*_):
        raise RuntimeError(raw)
    a._chat = post if "429" not in raw else a._chat
    a._post = post
    a.send("build the report")
    said = [e for e in ev if e["type"] == "error"][-1]["text"]
    ar = page.evaluate("s => errWords(s)", said)
    assert ar != said and not _left([ar]), (said, ar)


def test_the_other_ways_a_turn_gives_up_have_an_arabic_sentence():
    """Every fixed sentence the agent writes itself when a call to the model fails for good."""
    said = ["The model is busy right now (rate limited). Everything done so far is kept: press Try again, or send \"continue\", to pick up where it stopped.",
            "The model keeps failing: it returned a server error on every try. Everything done so far is kept. Switch to another model and send \"continue\", or try this one again later.",
            "Can't reach the model service. It did not answer for 3 min, so meshpool stopped waiting. Press Try again, or check the connection in Settings.",
            "Can't reach api.example.invalid. It did not answer for 15 min, so meshpool stopped waiting. Press Try again, or check the connection in Settings.",
            "Couldn't reach the model endpoint (api.example.invalid). Check the network and the endpoint address in Settings.",
            "The endpoint answers small requests, but this conversation's requests keep failing. Send a message to try again, or start a new chat.",
            "Stopped after 400 steps in one turn. What was done so far is kept. Send a message (for example \"continue\") to carry on. The limit is \"Max steps per reply\" in Settings (MH_MAX_STEPS; 0 = no limit)."]
    src = re.sub(r'"\s*\n\s*f?"', "", (UI.parent / "agent" / "core.py").read_text(encoding="utf-8")).replace('\\"', '"')
    for en, ar in zip(said, _ar(said, "err."), strict=True):
        assert ar and not _left([ar]), (en, ar)
        assert re.split(r" \(|\. |\d", en)[0].split(" the model service")[0].split(" api.")[0] in src, en     # still what the agent says


@pytest.mark.parametrize("width,height", [(1440, 900), (1280, 720)])
def test_the_last_set_up_step_shows_all_its_choices(page, width, height):
    """The Arabic sentence about the mode leaves room for the three choices too."""
    before = page.viewport_size
    page.set_viewport_size({"width": width, "height": height})
    try:
        left = choices_in_view(page)
        said = page.locator("#oMode").text_content()
        assert "{" not in said and "الإعدادات" in said, said
        assert left >= 16, left                    # the last 16 px of the list fade out
    finally:
        page.evaluate("() => { document.querySelector('#onb')?.remove(); }")
        page.set_viewport_size(before)
