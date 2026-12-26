"""Layout faults a hands-on tester found before 0.0.52: windows that did not fit a small screen, lines cut off beside free
space, and Arabic pages laid out from the left. Everything is measured in a real browser."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

SIZES = [(800, 600), (1024, 700)]


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    app = App(tmp_path_factory.mktemp("layout"), _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        pg.lang = request.param
        yield pg
        b.close()
    app.stop()


@pytest.fixture(autouse=True)
def fresh(page):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.evaluate("() => { $$('.dlg-scrim').forEach(x => x.remove()); $('#onb') && ($('#onb').hidden = true); newThread(); }")
    page.wait_for_timeout(150)


def _box(page, sel):
    return page.evaluate("s => { const r = $(s).getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height}; }", sel)


def test_cards_and_choices_start_where_the_language_starts(page):
    """The title, the text and the round mark of a choice sit on one side: the right one in Arabic."""
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'probe'; d.style.cssText = 'position:fixed;inset:0 auto auto 0;width:400px';
        d.innerHTML = '<button class="scopeopt" style="width:100%" aria-checked="true"><b>T</b><small>D</small></button>'; document.body.append(d); }""")
    try:
        got = page.evaluate("""() => { const at = e => { const g = document.createRange(); g.selectNodeContents(e); const r = g.getBoundingClientRect(), p = e.closest('button').getBoundingClientRect();
              return [Math.round(r.left - p.left), Math.round(p.right - r.right)]; };
            const c = getComputedStyle($('#probe button'), '::before');
            return {title: at($('#probe b')), text: at($('#probe small')), mark: [parseFloat(c.left), parseFloat(c.right)],
                    card: $$('.fcard').map(f => [at($('b', f)), at($('span', f))]), box: getComputedStyle($('#input')).direction}; }""")
    finally:
        page.evaluate("() => $('#probe').remove()")
    start, end = (1, 0) if page.lang == "ar" else (0, 1)
    assert got["title"][start] == got["text"][start] == 41, got           # 40 and the border, past the round mark
    assert got["mark"][start] == 14 and got["mark"][end] > 300, got
    assert got["card"], got
    for title, _ in got["card"]:
        assert title[start] <= 21 and title[end] > title[start], got
    assert got["box"] == ("rtl" if page.lang == "ar" else "ltr")          # the empty message box: its hint starts on that side


def test_a_typed_draft_takes_its_own_direction(page):
    page.fill("#input", "report.pdf")
    assert page.evaluate("() => getComputedStyle($('#input')).direction") == "ltr"
    page.fill("#input", "مرحبا")
    assert page.evaluate("() => getComputedStyle($('#input')).direction") == "rtl"
    page.fill("#input", "")


@pytest.mark.parametrize("size", SIZES)
def test_the_task_window_can_be_finished_on_a_small_screen(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("() => { taskDialog(); }")
    page.wait_for_selector("#tkName")
    d, row = _box(page, ".dlg"), _box(page, ".dlg .row")
    assert d["t"] >= 0 and d["b"] <= size[1] and row["b"] <= size[1], (d, row)
    page.mouse.move(size[0] / 2, size[1] / 2)
    page.mouse.wheel(0, 900)                                             # the wheel reaches the last field
    page.wait_for_timeout(200)
    c, row = _box(page, "#tkChange"), _box(page, ".dlg .row")
    assert c["b"] <= row["t"] and row["b"] <= size[1], (c, row)
    page.click(".dlg [data-a='0']")                                      # and the buttons are under the pointer
    assert not page.query_selector(".dlg")


def test_a_check_box_sits_beside_its_label(page):
    page.evaluate("() => { taskDialog(); }")
    c = _box(page, "#tkChange")
    assert c["w"] <= 20, c
    gap = page.evaluate("""() => { const l = $('#tkChange').closest('label'), g = document.createRange(); g.selectNode(l.lastChild);
        const t = g.getBoundingClientRect(), b = $('#tkChange').getBoundingClientRect(); return document.dir === 'rtl' ? b.left - t.right : t.left - b.right; }""")
    assert 0 <= gap <= 16, gap


@pytest.mark.parametrize("size", SIZES)
def test_a_long_question_keeps_its_buttons_on_screen(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("() => { ask({title: 'Delete these files?', text: 'One line of text. '.repeat(120), ok: 'Delete', cancel: 'Keep'}); }")
    d, row = _box(page, ".dlg"), _box(page, ".dlg .row")
    assert d["t"] >= 0 and d["b"] <= size[1] and row["b"] <= size[1], (d, row)


@pytest.mark.parametrize("width", [1440, 1024, 800])
def test_an_artifact_names_its_chat_however_long_the_name(page, width):
    name = "Quarterly board pack for the northern region with every appendix and the notes from March"
    page.set_viewport_size({"width": width, "height": 800})
    art = {"id": "a1", "name": "pack.xlsx", "path": "pack.xlsx", "root": "/tmp/x", "ext": "xlsx", "type": "Sheets", "tint": "", "updated": 1, "session_id": "s1", "session_title": name}
    page.route("**/api/hub/artifacts*", lambda r: r.fulfill(json={"artifacts": [art, dict(art, id="a2", session_title="Notes")], "types": {"Sheets": 2}}))
    try:
        page.evaluate("() => { G.art = null; goPage('artifacts'); }")
        page.wait_for_selector(".gchat")
        got = page.evaluate("""() => $$(".gchat").map(b => { b.scrollIntoView({block: "center"}); const r = b.getBoundingClientRect(), m = b.closest('.gm').getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return {w: r.width, inside: r.left >= m.left - 1 && r.right <= m.right + 1, hit: hit === b, tip: b.title, cut: b.scrollWidth > b.clientWidth}; })""")
        long, short = got
        assert long["inside"] and long["hit"] and long["w"] > 60, got    # as much of the name as fits, and it can be clicked
        assert name in long["tip"], got                                  # the whole name on hover
        assert short["inside"] and short["hit"] and not short["cut"], got
    finally:
        page.unroute("**/api/hub/artifacts*")


@pytest.mark.parametrize("width", [1440, 800])
def test_the_cost_line_uses_the_free_space(page, width):
    page.set_viewport_size({"width": width, "height": 700})
    page.evaluate("() => { S.wasMode = S.mode; S.mode = 'code'; S.today = {cost: 1.2345, calls: 9, unpriced_calls: 2}; S.cur = {id: 'x', view: {usage: {cost: 0.0312, calls: 3, unpriced_calls: 1}, events: []}}; renderBar(); }")
    try:
        got = page.evaluate("""() => { const h = $('.hl-hint'), t = $('#spendTxt').getBoundingClientRect(), l = $('.hintline').getBoundingClientRect();
            return {need: t.width, have: h.clientWidth, cut: h.scrollWidth > h.clientWidth, line: l.width}; }""")
        assert got["need"] < got["line"], got
        assert not got["cut"], got
    finally:
        page.evaluate("() => { S.cur = null; S.today = null; S.mode = S.wasMode; }")


def test_a_cancelled_sign_in_is_said_clear_of_the_button(page):
    page.evaluate("() => { store('onbFull', 1); showOnboarding(); const m = $('#oMpMsg'); m.className = 'credit onb-status bad'; m.textContent = 'Sign-in was cancelled.'; }")
    try:
        btn = page.evaluate("() => { const r = $('#oMpMsg').previousElementSibling.getBoundingClientRect(); return r.bottom; }")
        assert _box(page, "#oMpMsg")["t"] >= btn + 4, (btn, _box(page, "#oMpMsg"))
        same = page.evaluate("""() => { const p = document.createElement('i'); p.style.color = 'var(--ink)'; $('#oMpMsg').append(p);
            const r = [getComputedStyle($('#oMpMsg')).color, getComputedStyle(p).color]; p.remove(); return r; }""")
        assert same[0] == same[1], same                                  # what went wrong is not said in the grey of a footnote
    finally:
        page.evaluate("() => $('#onb')?.remove()")


def test_the_two_home_cards_have_the_same_padding(page):
    page.wait_for_selector(".fcard")
    assert len(set(page.evaluate("() => $$('.fcard').map(f => getComputedStyle(f).padding)"))) == 1


@pytest.mark.parametrize("width", [800, 1024, 1440])
def test_every_plugins_filter_is_on_screen(page, width):
    page.set_viewport_size({"width": width, "height": 700})
    page.evaluate("() => goPage('plugins')")
    page.wait_for_selector(".gtabs.pills button")
    got = page.evaluate("""() => { const t = $('.gtabs.pills'), r = t.getBoundingClientRect();
        return [t.scrollWidth - t.clientWidth, $$('button', t).map(b => { const q = b.getBoundingClientRect(); return q.left >= r.left - 1 && q.right <= r.right + 1; })]; }""")
    assert got[0] <= 0 and all(got[1]), got


def test_the_side_panel_shuts_on_a_page_and_comes_back_with_a_chat(page):
    open_ = "() => [!!S.panel, !$('#panel').hidden]"
    page.evaluate("() => { togglePanel('progress', true); }")
    page.evaluate("() => goPage('projects')")
    assert page.evaluate(open_) == [False, False]
    page.evaluate("() => openThread('nochat', true)")
    assert page.evaluate("() => [S.panel, $('#panel').hidden]") == ["progress", False]
    page.evaluate("() => { togglePanel(S.panel); goPage('projects'); openThread('nochat', true); }")
    assert page.evaluate(open_) == [False, False]                        # shut by hand: it stays shut


def test_no_account_yet_is_clear_of_the_sign_in_button(page):
    """The line under the button had a margin of -4 px: its top was under the button's edge and its focus ring."""
    page.evaluate("() => { store('onbFull', 1); showOnboarding(); }")
    try:
        # both in one step: the screen is still sliding in
        btn, line = page.evaluate("""() => [$('#oMpMsg').previousElementSibling.getBoundingClientRect().bottom,
            $('#oCredit').getBoundingClientRect().top]""")
        assert line >= btn + 8, (btn, line)
    finally:
        page.evaluate("() => $('#onb')?.remove()")


def test_file_names_and_the_line_of_steps_start_where_the_language_starts(page):
    """A Latin file name on a card, a tile or a banner lines up with the Arabic lines around it; the line that joins the
    steps is on the side they start from."""
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'probe'; d.style.cssText = 'position:fixed;inset:0 auto auto 0;width:300px';
        d.innerHTML = '<button class="pvcard" style="width:300px"><span class="pvcm"><b>a.xlsx</b><small>\\u0641\\u064a</small></span></button>'
          + '<div class="gcard art" style="width:300px"><div class="gm"><b>a.xlsx</b></div></div><button class="mk" style="width:300px"><span class="mkl">Docs</span></button>'
          + '<div class="gbanner" style="width:300px"><div><b>Title</b><span>Text</span></div></div>'
          + '<details class="work" open><summary>s</summary><div class="rows">x</div></details>'; document.body.append(d); }""")
    try:
        got = page.evaluate("""() => { const gaps = s => { const e = $('#probe ' + s), g = document.createRange(); g.selectNodeContents(e); const r = g.getBoundingClientRect(), p = $('#probe').getBoundingClientRect();
              return [Math.round(r.left - p.left), Math.round(p.right - r.right)]; }; const c = getComputedStyle($('#probe .rows'));
            return {names: ['.pvcm b', '.gm b', '.mkl', '.gbanner b', '.gbanner span'].map(s => [s, ...gaps(s)]), line: [parseFloat(c.borderLeftWidth), parseFloat(c.borderRightWidth)]}; }""")
    finally:
        page.evaluate("() => $('#probe').remove()")
    ar = page.lang == "ar"
    for name, left, right in got["names"]:
        assert (right < left) if ar else (left < right), (name, got)
    assert got["line"] == ([0, 1] if ar else [1, 0]), got
