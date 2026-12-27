"""G1: a picture the make_image tool made, on the page: drawn large under the reply, each version with Download, Edit and
Try again (buttons [data-pic="download"], [data-pic="edit"] and [data-pic="again"] beside its picture), in English and
Arabic. The turn's "files" event says which files are made pictures: "image": {"prompt": ...} (test_make_image.py).
Skipped when no Chromium can start here."""
from __future__ import annotations

import re
import socket

import pytest

pytest.importorskip("playwright.sync_api")

from f1_support import App, new_page, sync_api  # noqa: E402
from test_make_image import _png  # noqa: E402
from test_ui_persona019 import _root  # noqa: E402
from test_ux018 import _fake_chat  # noqa: E402

NAMES = {"en": {"download": "Download", "edit": "Edit", "again": "Try again"},
         "ar": {"download": "تنزيل", "edit": "تعديل", "again": "حاول"}}

# Every made picture on the page: its file, its loaded and drawn width, and the names of the buttons that are its own.
DRAWN = """names => names.map(n => {
    const im = [...document.querySelectorAll('#col img')].find(i => i.offsetWidth && decodeURIComponent(i.src).includes(n));
    if (!im) return {n, none: true};
    let box = im; while (box.id !== 'col' && !box.querySelector('[data-pic]')) box = box.parentElement;
    const by = {}; if (box.id !== 'col') for (const b of box.querySelectorAll('[data-pic]'))
        (by[b.dataset.pic] ||= []).push((b.getAttribute('aria-label') || b.textContent).trim());
    return {n, loaded: im.naturalWidth, wide: im.offsetWidth, buttons: by}; })"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("mkimg-" + request.param)
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param})
    try:
        (tmp / "proj").mkdir()
        for i in range(1, 5):
            (tmp / "proj" / f"red fox {i}.png").write_bytes(_png(400, 400, color=(50 * i, 60, 90)))
        (tmp / "proj" / "chart.png").write_bytes(_png(400, 300))
        with sync_api.sync_playwright() as pw:
            b, pg = new_page(pw, app, 1280, 900)
            pg.evaluate("() => { $('#onb') && ($('#onb').hidden = true); }")
            pg.lang, pg.proj = request.param, str(tmp / "proj")
            yield pg
            b.close()
    finally:
        app.stop()


def _made(page, cid: str, *names, said="Here they are.", image=True) -> list:
    _fake_chat(page, cid)
    _root(page, page.proj)
    files = [{"path": n, "name": n, "size": 900, "inside": True, "new": True, "abs": f"{page.proj}/{n}",
              **({"image": {"prompt": "a red fox in the snow", "size": "1024x1024"}} if image else {})} for n in names]
    page.evaluate("""([files, said]) => { for (const e of [{type: "user", text: "Make me a picture of a red fox", i: 0},
        {type: "assistant", text: said, i: 1}, {type: "files", files, broken: [], missing: [], i: 2}, {type: "turn_end", i: 3}]) applyEv(e); }""", [files, said])
    page.wait_for_timeout(1200)
    return page.evaluate(DRAWN, list(names))


@pytest.mark.parametrize("count", [1, 2, 4])
def test_every_version_is_shown_with_its_own_three_buttons(page, count):
    names = [f"red fox {i}.png" for i in range(1, count + 1)]
    for got in _made(page, f"t-mkimg-{count}", *names):
        assert got.get("loaded") == 400 and got["wide"] >= 150, got          # a picture to look at, not a card's thumbnail
        assert set(got["buttons"]) == {"download", "edit", "again"}, got
        for what, said in got["buttons"].items():
            assert len(said) == 1 and NAMES[page.lang][what] in said[0], (what, got)
            if page.lang == "ar":
                assert not re.search(r"[A-Za-z]{3,}", re.sub("\u2066[^\u2069]*\u2069", "", said[0])), said


def test_a_picture_the_reply_already_shows_has_its_buttons_too(page):
    got = _made(page, "t-mkimg-named", "red fox 1.png", said="Here it is.\n\n![fox](<red fox 1.png>)")[0]
    assert set(got.get("buttons") or {}) == {"download", "edit", "again"}, got


def test_a_chart_a_script_drew_has_no_try_again(page):
    got = _made(page, "t-mkimg-chart", "chart.png", image=False)[0]
    assert got.get("loaded") == 400 and not got["buttons"], got


def test_edit_puts_the_picture_in_the_message_box(page):
    _made(page, "t-mkimg-edit", "red fox 1.png")
    page.click("#col [data-pic='edit']", timeout=3000)
    page.wait_for_function("() => S.attachments.length === 1", timeout=5000)
    assert page.evaluate("() => S.attachments[0].name") == "red fox 1.png"
    assert page.evaluate("() => ['TEXTAREA', 'INPUT'].includes(document.activeElement.tagName) || document.activeElement.isContentEditable")
    page.evaluate("() => { S.attachments.length = 0; }")


def test_try_again_asks_for_the_same_picture(page):
    _made(page, "t-mkimg-again", "red fox 1.png")
    page.evaluate("""() => { window._sent = []; window._fetch = window.fetch; window.fetch = async (u, o) => {
        if (o?.method === "POST" && String(u).includes("/api/agent/t-mkimg-again")) { window._sent.push(String(o.body)); return new Response("{}", {headers: {"Content-Type": "application/json"}}); }
        return window._fetch(u, o); }; }""")
    try:
        page.click("#col [data-pic='again']", timeout=3000)
        page.wait_for_function("() => window._sent.length > 0", timeout=5000)
        assert "a red fox in the snow" in page.evaluate("() => window._sent.join()")
    finally:
        page.evaluate("() => { window.fetch = window._fetch; }")


def test_download_saves_the_picture(page):
    _made(page, "t-mkimg-dl", "red fox 1.png")
    page.evaluate("() => { window._dl = []; window._pvd = pvDownload; pvDownload = (r, p) => window._dl.push(p); }")
    try:
        page.click("#col [data-pic='download']", timeout=3000)
        assert page.evaluate("() => window._dl") == ["red fox 1.png"]
    finally:
        page.evaluate("() => { pvDownload = window._pvd; }")
    assert page.errors == [], page.errors


@pytest.mark.parametrize("state", ["running", "done"])
def test_the_step_has_a_plain_name(page, state):
    """A tool the page does not know is shown by its code name."""
    _fake_chat(page, "t-mkimg-step-" + state)
    page.evaluate("""done => { const ev = [{type: "user", text: "A fox", i: 0}, {type: "tool_start", id: "c1", name: "make_image", summary: "a red fox", i: 1}];
        if (done) ev.push({type: "tool_end", id: "c1", name: "make_image", ok: true, output: "Saved red fox 1.png", secs: 3, i: 2});
        ev.forEach(e => applyEv(e)); }""", state == "done")
    page.wait_for_timeout(600)
    said = page.evaluate("() => $('#col .tn').textContent")
    assert not re.search(r"(?i)make[_ ]image", said), said
    assert re.search("picture" if page.lang == "en" else "صورة", said), said


def test_the_plus_menu_starts_a_picture(page):
    """Someone who does not know meshpool makes pictures finds it where files are added."""
    _fake_chat(page, "t-mkimg-plus")
    page.evaluate("() => { $('#input').value = ''; plusMenu($('#attBtn')); }")
    said = "Make a picture" if page.lang == "en" else "إنشاء صورة"
    page.get_by_role("menuitem", name=said).first.click(timeout=3000)
    assert page.evaluate("() => $('#input').value").strip()
    assert page.evaluate("() => document.activeElement.id") == "input"
    page.evaluate("() => { $('#input').value = ''; }")
    assert page.errors == [], page.errors


@pytest.mark.parametrize("title,ar", [("Make 5 pictures for about $1.25?", "1.25"), ("Each picture costs about $0.25.", "0.25"),
                                      ("Making 5 pictures for about $1.25.", "1.25")])
def test_the_price_is_in_the_chosen_language(page, title, ar):
    said = page.evaluate("t => t.startsWith('Making') ? plainStatus(t) : t.startsWith('Each') ? apLine(t) : apTitle(t)", title)
    assert ar in said and (page.lang == "en" or not re.search("[A-Za-z]", said)), said


@pytest.mark.parametrize("stage,en,ar", [("Reading your request and planning the work", "Making a picture", "جارٍ إنشاء صورة"),
                                         ("Making picture 2 of 4", "Making picture 2 of 4", "جارٍ إنشاء الصورة 2 من 4")])
def test_the_working_line_says_a_picture_is_being_made(page, stage, en, ar):
    """The turn's first line ("Reading your request ...") stayed in English for as long as the picture took."""
    said = page.evaluate("s => jobWords({jobStageRaw: s, jobStage: s, activityTool: 'make_image'})", stage)
    assert re.sub("[\u2066-\u2069]", "", said) == (en if page.lang == "en" else ar)
