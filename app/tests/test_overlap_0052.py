"""Faults testkit/overlap_audit.js found on the screens of 0.0.52: things that lay on each other, names cut with no "...",
targets too small to hit and rows whose parts missed each other by a few pixels. Measured in a real browser."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

LONG = "supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12"
BOX = """const box = e => { const r = (typeof e === 'string' ? $(e) : e).getBoundingClientRect();
    return {l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height, m: (r.top + r.bottom) / 2}; };
  const words = e => { const g = document.createRange(); g.selectNodeContents(e); return g.getBoundingClientRect().width; };"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("overlap"), _port(), _port())
    pid = app.api("/api/pj", {"name": "Website redesign"})["id"]
    app.api(f"/api/pj/{pid}", {"pinned": True})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        yield pg
        b.close()
    app.stop()


@pytest.fixture(autouse=True)
def fresh(page):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.evaluate("""() => { $$('.dlg-scrim, .pop').forEach(x => x.remove()); $('.modal') && closeSettings();
        $('#onb') && ($('#onb').hidden = true); S.attachments = []; renderAttach(); newThread(); }""")
    page.wait_for_timeout(200)


def _js(page, body, arg=None):
    return page.evaluate("async a => { " + BOX + body + " }", arg)


def _open(page, sec):
    page.evaluate("s => document.querySelector('.modal') ? renderSection(s) : openSettings(s)", sec)
    page.wait_for_function("s => window.SET_PAGE?.childNodes.length && document.querySelector('#mbody').dataset.sec === s"
                           " && !document.querySelector('#mbody').classList.contains('loading')", arg=sec, timeout=30000)
    page.wait_for_timeout(200)


def _attach(page):
    page.evaluate("""n => { S.attachments = [1, 2, 3, 4, 5].map(i => ({name: i === 2 ? n + '.xlsx' : 'Report ' + i + '.pdf', path: '/tmp/x' + i}));
        renderAttach(); }""", LONG)


# ---------- nothing lies on anything else
def test_files_on_a_new_chat_lie_on_nothing(page):
    """A second line of files lay on the cards by the message box, over their buttons. They stand inside the box, which grows."""
    _attach(page)
    got = _js(page, "return {row: box('#attachRow'), box: box('.composer'), text: box('#input'), below: $('.homebelow') ? box('.homebelow') : null, chips: $$('#attachRow .att-chip').map(box), name: $$('#attachRow .att-chip span').map(e => box(e).w), x: $$('#attachRow button').map(box)};")
    ch = got["chips"]
    assert all(a["r"] <= b["l"] or b["r"] <= a["l"] or a["b"] <= b["t"] or b["b"] <= a["t"] for i, a in enumerate(ch) for b in ch[i + 1:]), ch
    assert got["row"]["t"] >= got["box"]["t"] and got["row"]["b"] <= got["text"]["t"] + 1, got
    assert min(c["l"] for c in ch) - got["box"]["l"] >= 8 and got["box"]["r"] - max(c["r"] for c in ch) >= 8, got
    assert not got["below"] or got["below"]["t"] >= got["box"]["b"], got
    assert min(got["name"]) >= 40, got["name"]                             # enough of each name to read
    assert all(b["w"] >= 24 and b["h"] >= 24 for b in got["x"]), got["x"]


def test_files_in_a_chat_do_not_touch_the_edge_of_the_box(page):
    page.fill("#input", "hello")
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg-user", timeout=30000)
    page.wait_for_function("() => !document.querySelector('.homeview')")
    _attach(page)
    got = _js(page, "return {box: box('.composer'), chip: box('#attachRow .att-chip')};")
    assert got["chip"]["t"] - got["box"]["t"] >= 8, got


def test_a_question_shows_its_card_and_no_error(page):
    """Showing the card threw, so "Could not show this item." stood under every question."""
    page.fill("#input", "hello")
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg-user", timeout=30000)
    page.wait_for_function("() => S.cur && !S.cur.stage && !S.cur.working && document.querySelector('#col .turnfoot')", timeout=60000)      # the reply is whole: no redraw takes the card away
    page.evaluate("""() => applyEv({type: 'question', id: 'q1', timeout_s: 600, questions: [{question: 'Which quarter?', header: 'Quarter',
        options: [{label: 'Q3', recommended: true}, {label: 'Q2'}]}]})""")
    page.wait_for_selector(".qq")
    assert "Could not show" not in page.inner_text("#col")


# ---------- names end in "..." and buttons keep their words
def test_a_long_branch_and_a_long_project_end_in_dots(page):
    got = _js(page, """const real = [api, curMode, curRoot]; curMode = () => 'code'; curRoot = () => '/tmp/x'; const was = $('#branchChip'); was?.removeAttribute('id');
        window.api = async (u, ...r) => u.startsWith('/api/git?') ? {repo: true, branch: 'feature/' + a, dirty: 2} : real[0](u, ...r);
        const bar = document.createElement('div'); bar.className = 'topbar'; bar.innerHTML = '<span id="branchChip"></span>'; document.body.append(bar);
        const list = document.createElement('div'); list.style.width = '200px';
        list.innerHTML = `<ul class="klist"><li><span class="kn">${a}.md<small>28 B</small></span></li></ul><span class="lp-t" style="display:block">${a}<small>x</small></span>`; document.body.append(list);
        try { S.branchHTML = {}; S.branchAt = {}; await renderBranch(true); const c = $('#brChip .cl');
          return {cut: c && getComputedStyle(c).textOverflow, over: c && c.scrollWidth > c.clientWidth, chip: box('#brChip').w,
                  rows: [...list.querySelectorAll('.kn, .lp-t')].map(e => getComputedStyle(e).display + ' ' + getComputedStyle(e).textOverflow)}; }
        finally { [api, curMode, curRoot] = real; bar.remove(); list.remove(); if (was) was.id = 'branchChip'; }""", LONG + LONG)
    assert got["cut"] == "ellipsis" and got["over"] and got["chip"] <= 281, got
    assert got["rows"] == ["block ellipsis"] * 2, got                      # a flex box cuts its own words without "..."


def test_the_folder_and_repository_windows_show_whole_buttons(page):
    for name, sel in (("browseFolder('')", ".dlg.fb [data-a='1']"), ("openGithubPicker()", "#ghGo")):
        page.evaluate("() => { " + name + "; }")
        page.wait_for_selector(sel)
        page.wait_for_timeout(600)
        got = _js(page, "const e = $(a), d = box('.dlg'); return {w: words(e), in: e.clientWidth, b: box(e), d, rows: $('.dlg .row').scrollWidth - $('.dlg .row').clientWidth};", sel)
        assert got["w"] <= got["in"] and got["b"]["r"] <= got["d"]["r"] and got["rows"] <= 0, (name, got)
        assert got["d"]["b"] - got["b"]["b"] <= 24, (name, got)              # no empty strip under the buttons
        page.evaluate("() => $$('.dlg-scrim').forEach(x => x.remove())")


# ---------- everything to click is at least 24 by 24
def test_nothing_in_settings_is_too_small_to_click(page):
    small = {}
    for sec in ("notify", "suggest", "personal", "permissions", "skills", "plugins", "about", "import"):
        _open(page, sec)
        got = _js(page, """return [...$('#mbody').querySelectorAll('summary, input[type=checkbox], .linkbtn')].filter(e => e.checkVisibility()).map(e => {
            const r = box(e.closest('label') || e), up = d => { const h = document.elementFromPoint(r.l + 8, r.m + d); return h && (h === e || (h.closest('label') || h.closest('summary, .linkbtn')) === (e.closest('label') || e)); };
            if (r.h >= 23.9) return null; e.scrollIntoView({block: 'center'}); Object.assign(r, box(e.closest('label') || e));      // a switch is 18 px and takes clicks around it
            return up(-11.5) && up(11.5) ? null : [e.id || e.textContent.trim().slice(0, 30), r.h]; }).filter(Boolean);""")
        if got:
            small[sec] = got
    assert not small


def test_the_search_tabs_are_not_squashed(page):
    page.set_viewport_size({"width": 1024, "height": 700})
    page.evaluate("() => { openSearch(); }")
    page.wait_for_selector(".srch-tabs button")
    page.wait_for_timeout(500)
    got = _js(page, "$('.srch-tabs').nextElementSibling.innerHTML = '<p>A result</p>'.repeat(60); return {bar: box('.srch-tabs'), t: $$('.srch-tabs button').map(box)};")
    page.keyboard.press("Escape")
    assert all(t["h"] >= 24 and t["b"] <= got["bar"]["b"] + 1 for t in got["t"]), got


# ---------- rows and columns line up
def test_the_side_list_has_one_left_edge(page):
    page.wait_for_selector(".th.pr .pi svg")
    got = _js(page, """const nav = $('.nv svg'), row = nav.closest('.nv'); const txt = e => { const g = document.createRange(), w = document.createTreeWalker(e, 4); let n; while ((n = w.nextNode()) && !n.nodeValue.trim()); g.selectNodeContents(n); return g.getBoundingClientRect().left; };
        return {icon: [nav, $('.th.pr .pi svg'), $('#sideAddFolder svg')].map(e => box(e).l), text: [row, $('.th.pr'), $('#sideAddFolder')].map(txt),
                mid: [box('.th.pr .pi svg').m, box('.th.pr').m], foot: box('.side-foot .iconbtn').w};""")
    for k in ("icon", "text"):
        assert max(got[k]) - min(got[k]) <= 1.3, got
    assert abs(got["mid"][0] - got["mid"][1]) <= 1.3 and got["foot"] <= 40, got


def test_a_row_of_a_list_lines_up(page):
    """The star, the badge and the cross stood 4 to 5 px off the button beside them."""
    for sec, sel in (("models", ".rows2 li .iconbtn"), ("skills", ".rows2 li .iconbtn")):
        _open(page, sec)
        page.wait_for_selector(".rows2 li .btn", timeout=30000)
        miss = _js(page, "return $$('.mbody .rows2 li').filter(l => l.querySelector('.btn') && l.querySelector('.iconbtn')).slice(0, 8).map(l => Math.abs(box(l.querySelector('.btn')).m - box(l.querySelector('.iconbtn')).m));", sel)
        assert miss and max(miss) <= 1.3, (sec, miss)


def test_settings_blocks_share_one_width_and_edge(page):
    _open(page, "skills")
    got = _js(page, "return [box('.mbody .dropzone'), box('.mbody .rows2')];")
    assert abs(got[0]["l"] - got[1]["l"]) <= 1 and abs(got[0]["w"] - got[1]["w"]) <= 1, got
    _open(page, "notify")
    got = _js(page, "return [box('#qhOn').l, box('#qhS').l];")
    assert abs(got[0] - got[1]) <= 1, got
    _open(page, "permissions")
    assert _js(page, "return $$('.mbody .rows2').filter(e => !e.children.length && e.checkVisibility()).length;") == 0   # an empty list drew a 2 px line
    _open(page, "caps")
    got = _js(page, "return {adv: $$('.madv button').map(e => box(e).w), top: $$('.mnav > button').map(e => box(e).w)};")
    assert got["adv"] and max(got["adv"] + got["top"][:4]) - min(got["adv"] + got["top"][:4]) <= 1, got


def test_the_new_task_window_has_even_gaps(page):
    page.evaluate("() => { taskDialog(); }")
    page.wait_for_selector("#tkName")
    gaps = _js(page, """const f = ['#tkName', '#tkPrompt', '#tkWhen', '#tkKind', '#tkSkip'].map(s => box($(s).closest('.field'))), i = ['#tkName', '#tkPrompt', '#tkWhen', '#tkKind'].map(s => box(s));
        return i.map((b, n) => Math.round(f[n + 1].t - b.b));""")
    assert max(gaps) - min(gaps) <= 8, gaps


@pytest.mark.parametrize("w", [800, 1280])
def test_a_long_note_stays_inside_the_chat(page, w):
    """At 800 px a long note was wider than the chat: it lay on the sidebar and ran out of the window."""
    page.set_viewport_size({"width": w, "height": 600})
    page.wait_for_timeout(400)
    page.evaluate("() => toast('Saved the report and the two workbooks in the project folder, and closed the preview. '.repeat(3), 9000, {label: 'Undo', fn: () => {}})")
    page.wait_for_timeout(400)
    got = _js(page, "return {t: box('#toasts .toast'), m: box('#main')};")
    assert got["t"]["l"] >= got["m"]["l"] + 8 and got["t"]["r"] <= got["m"]["r"] - 8, got


def test_a_chat_being_renamed_has_nothing_on_its_name(page):
    page.fill("#input", "hello")
    page.keyboard.press("Enter")
    page.wait_for_selector(".th[data-id]", timeout=30000)
    page.wait_for_function("() => S.cur && S.cur.id && document.querySelector(`.th[data-id='${S.cur.id}']`)", timeout=30000)
    page.evaluate("() => startRename(S.cur.id)")
    page.wait_for_selector(".th .rn", timeout=5000)
    assert page.evaluate("() => { const r = document.querySelector('.th .rn').getBoundingClientRect(); return document.elementFromPoint(r.right - 4, r.top + r.height / 2).className; }") == "rn"


def test_the_empty_space_beside_a_short_note_takes_no_click(page):
    """A short note over a long one stood in a box as wide as the long one: the buttons of a reply beside the short note
    looked free and could not be clicked."""
    page.evaluate("""() => { document.querySelectorAll('#toasts .toast').forEach(t => t.remove());
        toast('Moved to the project', 9000, {label: 'Undo', fn: () => {}}); toast('Could not open the workbook because another program is using it. '.repeat(2), 9000); }""")
    page.wait_for_timeout(300)
    got = page.evaluate("""() => { const [a, b] = [...document.querySelectorAll('#toasts .toast')].slice(-2).map(t => t.getBoundingClientRect());
        const at = (x, y) => !!document.elementFromPoint(x, y)?.closest('#toasts');
        return {room: a.left - b.left, beside: at((a.left + b.left) / 2, a.top + a.height / 2), on: at(a.left + a.width / 2, a.top + a.height / 2)}; }""")
    assert got["room"] > 20 and got["on"] and not got["beside"], got
