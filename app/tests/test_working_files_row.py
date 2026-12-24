"""The row under a turn's cards for the steps on the way to its result ("12 working files", agent/tidy.py): the same cards
behind one quiet line, and "Put back" for a heap that was put away. Skipped when no Chromium can start here."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_wf_ui018 import _boot, _fake_chat, app, page  # noqa: E402,F401

SHOTS = os.environ.get("MESHPOOL_TEST_SHOTS", "")        # a folder: pictures of every state, to look at

TURN = """([files, more, stamp]) => {
    applyEv({type: "user", text: "Make a deck about tea", i: 0});
    const card = n => ({path: n, name: n, size: 9, inside: true, abs: "/x/" + n});
    const working = files.length ? {files, away: stamp, put: stamp ? files : []} : null;
    for (const e of [{type: "assistant", text: "The deck is ready: Tea.pptx.", i: 1},
                     {type: "status", text: "68 working files were put away in .meshpool/work/x: a.", put_away: stamp || "x", i: 2},
                     {type: "files", files: [card("Tea.pptx"), card("Notes.pdf")], broken: [], missing: [], ...(more ? {more} : {}), ...(working ? {working} : {}), i: 3},
                     {type: "turn_end", i: 4}]) applyEv(e);
    S.cur.ready = true; }"""
STATE = """() => { const el = document.querySelector('#col .pvsteps'), foot = document.querySelector('#col .turnfoot');
    if (!el) return null;
    const btn = el.querySelector('.pvsbtn'), back = el.querySelector('[data-putback]');
    return {text: btn.innerText.trim(), open: btn.getAttribute('aria-expanded'), shown: [...el.querySelectorAll('.pvcard')].filter(c => c.offsetParent).map(c => c.dataset.pv),
            back: back.offsetParent ? back.innerText : "", main: [...document.querySelectorAll('#col .pvcards')].filter(r => !el.contains(r)).flatMap(r => [...r.querySelectorAll('.pvcard')].map(c => c.dataset.pv)),
            order: [...foot.parentElement.children].slice([...foot.parentElement.children].indexOf(foot)).map(x => x.className.split(' ')[0]), focus: document.activeElement === btn}; }"""


def _turn(page, cid, files, more=0, stamp=""):
    _fake_chat(page, cid, view={"workdir": page.app["work"]})
    page.evaluate(TURN, [files, more, stamp])


def _shot(page, name):
    if SHOTS:
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"))


def test_the_steps_are_one_line_that_opens_to_the_same_cards(page):
    _turn(page, "t-steps", ["build_deck.py", "data/sales.csv"])
    got = page.evaluate(STATE)
    assert (got["text"], got["open"], got["shown"], got["back"]) == ("2 working files", "false", [], ""), got
    assert got["main"] == ["Notes.pdf", "Tea.pptx"] and got["order"][:3] == ["turnfoot", "pvcards", "pvsteps"], got
    assert "put away" not in page.inner_text("#col")
    top = page.evaluate("document.querySelector('.pvsbtn').getBoundingClientRect().top")
    _shot(page, "closed")
    page.focus(".pvsbtn")
    page.keyboard.press("Enter")
    got = page.evaluate(STATE)
    assert got["open"] == "true" and got["shown"] == ["build_deck.py", "data/sales.csv"] and got["focus"], got
    assert page.locator(".pvsteps [data-pvshow]").count() == 2                    # Show in folder, as on every card
    assert abs(page.evaluate("document.querySelector('.pvsbtn').getBoundingClientRect().top") - top) < 1
    assert page.evaluate("document.getElementById(document.querySelector('.pvsbtn').getAttribute('aria-controls')) !== null")
    _shot(page, "open")
    page.evaluate("document.querySelector('#col .pvcards')._redraw?.()")              # a redraw of the cards leaves the row open
    assert page.evaluate(STATE)["open"] == "true"
    page.keyboard.press("Space")
    assert page.evaluate(STATE)["shown"] == []
    assert page.errors == [], page.errors


def test_a_turn_without_steps_has_no_row_and_one_step_is_said_in_the_singular(page):
    _turn(page, "t-none", [])
    assert page.evaluate(STATE) is None
    _turn(page, "t-one", ["build.py"], more=12)
    assert page.evaluate(STATE)["text"] == "1 working file"
    assert "12 more in the folder" in page.inner_text("#col")
    assert page.errors == [], page.errors


def test_a_heap_put_away_says_so_and_comes_back(page):
    files = [f"diag_{i}.py" for i in range(68)]
    _turn(page, "t-heap", files, stamp="20261223-101500")
    got = page.evaluate(STATE)
    assert (got["text"], got["back"]) == ("68 working files put away", "Put back"), got
    top = page.evaluate("document.querySelector('.pvsbtn').getBoundingClientRect().top")
    page.click(".pvsbtn")
    page.wait_for_timeout(300)
    assert abs(page.evaluate("document.querySelector('.pvsbtn').getBoundingClientRect().top") - top) < 1      # a long list does not scroll it away
    got = page.evaluate(STATE)
    assert len(got["shown"]) == 30 and got["shown"][0] == ".meshpool/work/20261223-101500/diag_0.py", got["shown"][:2]
    _shot(page, "away")
    page.click(".pvsteps .pvmore")
    assert len(page.evaluate(STATE)["shown"]) == 68
    asked = page.evaluate("""async () => { const calls = [], real = window.fetch;
        window.fetch = async (u, o) => String(u).includes("/put_back") ? (calls.push([String(u).split("?")[0], JSON.parse(o.body).away]), new Response("{}", {headers: {"Content-Type": "application/json"}})) : real(u, o);
        document.querySelector("[data-putback]").focus(); document.querySelector("[data-putback]").click(); await new Promise(r => setTimeout(r, 200)); window.fetch = real; return calls; }""")
    assert asked == [["/api/agent/t-heap/put_back", "20261223-101500"]], asked
    page.evaluate("applyEv({type: 'put_back', away: '20261223-101500', back: ['diag_1.py'], stay: ['diag_0.py'], i: 5})")
    got = page.evaluate(STATE)
    assert (got["text"], got["back"], got["shown"][:2]) == ("1 working file put away", "Put back", [".meshpool/work/20261223-101500/diag_0.py", "diag_1.py"]), got
    page.evaluate("applyEv({type: 'put_back', away: '20261223-101500', back: ['diag_0.py'], stay: [], i: 6})")
    got = page.evaluate(STATE)
    assert (got["text"], got["back"], got["shown"][0], got["focus"]) == ("68 working files", "", "diag_0.py", True), got
    _shot(page, "back")
    assert page.errors == [], page.errors


@pytest.mark.parametrize("lang, dark, width", [("ar", False, 1280), ("ar", True, 480), ("en", True, 480)])
def test_the_row_fits_in_both_languages_and_a_small_window(page, lang, dark, width):
    page.evaluate("l => post('/api/settings', {values: {MH_UI_LANG: l}})", lang)
    page.evaluate("d => localStorage.setItem('mp_theme', JSON.stringify(d ? 'dark' : 'light'))", dark)
    try:
        _boot(page, page.app)
        page.set_viewport_size({"width": width, "height": 700})
        _turn(page, "t-fit", [f"diag_{i}.py" for i in range(68)], stamp="20261223-101500")
        got = page.evaluate(STATE)
        assert "68" in got["text"] and got["back"]
        box = page.evaluate("""() => { const r = x => { const b = x.getBoundingClientRect(); return [b.left, b.right]; };
            return {row: r(document.querySelector('.pvsteps')), btn: r(document.querySelector('.pvsbtn')), back: r(document.querySelector('[data-putback]')), dir: document.documentElement.dir}; }""")
        assert all(box["row"][0] - 5 <= box[k][0] and box[k][1] <= box["row"][1] + 5 for k in ("btn", "back")), box
        assert (box["btn"][0] > box["back"][0]) == (lang == "ar"), box
        _shot(page, f"fit-{lang}-{width}-closed")
        page.click(".pvsbtn")
        _shot(page, f"fit-{lang}-{'dark' if dark else 'light'}-{width}")
    finally:
        page.evaluate("() => post('/api/settings', {values: {MH_UI_LANG: 'en'}})")
    assert page.errors == [], page.errors


def test_put_back_reaches_the_folder_through_the_running_app(page):
    """The button's call, through the real server: it had no route of its own, and answered "not found"."""
    work = Path(page.app["work"]) / "put-back"
    away = work / ".meshpool" / "work" / "20261223-101500" / "steps"
    away.mkdir(parents=True)
    (away / "diag_1.py").write_text("print(1)")
    sid = page.evaluate("""async d => { await post('/api/projects', {action: 'add', path: d});
        const s = await post('/api/agent', {workdir: d, harness: 'meshpool-work', kind: 'cowork'}); openThread(s.id, true); return s.id; }""", str(work))
    page.wait_for_function("id => S.cur && S.cur.id === id && S.cur.view && S.cur.ready", arg=sid)
    page.wait_for_timeout(1500)
    page.evaluate(TURN, [["steps/diag_1.py"], 0, "20261223-101500"])
    page.click("[data-putback]")
    page.wait_for_function("() => document.querySelector('.pvsbtn').innerText.trim() === '1 working file'", timeout=5000)      # at once, not on the next visit
    assert "back" in page.inner_text(".toast")
    assert (work / "steps" / "diag_1.py").read_text() == "print(1)" and not (work / ".meshpool" / "work" / "20261223-101500").exists()


def test_a_saved_chat_shows_the_row_once(page):
    """A chat that is opened again is drawn off screen (S.cur.stage): the row came twice, over and under the cards."""
    _fake_chat(page, "t-saved", view={"workdir": page.app["work"]})
    page.evaluate("S.cur.stage = document.createElement('div')")
    page.evaluate(TURN, [["build.py", "a.csv"], 0, ""])
    page.evaluate("""() => { applyEv({type: 'checkpoint', turns: [{n: 1, changed: [{path: 'Tea.pptx', status: 'new'}]}], i: 5});
        $('#col').append(...S.cur.stage.childNodes); S.cur.stage = null; }""")
    assert page.locator("#col .pvsteps").count() == 1
    order = page.evaluate(STATE)["order"]
    assert order.index("pvcards") < order.index("pvsteps"), order
    assert page.errors == [], page.errors
