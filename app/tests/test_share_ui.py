"""G6: what the person sees of an export. The contract of the routes is in test_share_export.py and test_share_page.py.

One small dialog (ui/share.js, #shareDlg, role=dialog), opened from two places: the share button at the top right, under
"Copy as Markdown" and "Save as a file", as "PDF, Word or web page...", and the button [data-ra="export"] ("Export this
reply") under each reply. It asks what goes in, already chosen by where it was opened from: input[name=sh_what] (chat,
reply), the kind of file: input[name=sh_fmt] (pdf first, docx, html), and #shSteps "Include the steps", off. #shGo or Enter saves. Opened
from the top there is no "This reply" to choose. While the file is made the button says so and the dialog stays; then it
closes, the focus is back where it was, and the toast is "Saved ... to Downloads" with "Show". When it cannot be made,
the reason stands in the dialog (role=alert) and the choices stay. The page draws the formulas and diagrams of what is
exported, on the screen or not, and sends them along as `rich`.

A page the person made: "One file that works offline" and "Zip with all its files" in the menu of its preview.
Skipped when no Chromium can start here."""
from __future__ import annotations

import json
import re
import socket

import pytest

pytest.importorskip("playwright.sync_api")

from f1_support import App, new_page, sync_api  # noqa: E402
from test_ui_persona019 import _root  # noqa: E402
from test_ux018 import _fake_chat  # noqa: E402

GRAPH = "graph TD; A[Start]-->B[نهاية];"
REPLY = f"## Costs\n\nThe area is \\(a^2\\).\n\n```mermaid\n{GRAPH}\n```\n"
SAY = {"en": ("PDF, Word or web page", "Export this reply", "Downloads", "One file that works offline", "Zip with all its files"),
       "ar": ("PDF أو Word أو صفحة ويب", "تصدير هذا الرد", "التنزيلات", "ملف واحد يعمل بلا إنترنت", "ملف zip بكل ملفاتها")}


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("share-" + request.param)
    app = App(tmp, _port(), _port(), extra_env={"MH_UI_LANG": request.param, "MH_DOWNLOADS_DIR": str(tmp / "Downloads")})
    try:
        with sync_api.sync_playwright() as pw:
            b, pg = new_page(pw, app, 1280, 800)
            pg.evaluate("() => { $('#onb') && ($('#onb').hidden = true); }")
            pg.lang, pg.tmp, pg.sent, pg.answer = request.param, tmp, [], None

            def saved(route):
                pg.sent.append(json.loads(route.request.post_data))
                st, r = pg.answer or (200, {"ok": True, "path": "/x/Bakery.pdf", "name": "Bakery.pdf", "size": 9, "not_inside": [], "missing": []})
                route.fulfill(status=st, content_type="application/json", body=json.dumps(r))
            pg.route(re.compile(r"/api/share/(save|page)$"), saved)
            yield pg
            b.close()
    finally:
        app.stop()


@pytest.fixture
def two(page):
    """A chat of two answers, the formula and the diagram in the second."""
    page.keyboard.press("Escape")
    page.sent.clear()
    page.answer = None
    _fake_chat(page, "t-share")
    page.evaluate("""r => { S.cur.view.title = 'Bakery'; S.cur.ready = true; renderTop();
        for (const e of [{type: "user", text: "First?", i: 0}, {type: "assistant", text: "One. \\\\(q^3\\\\)", i: 1}, {type: "turn_end", i: 2},
          {type: "user", text: "Second?", i: 3}, {type: "assistant", text: r, i: 4}, {type: "turn_end", i: 5}])
          { if (!S.cur.log.some(x => x.i === e.i)) S.cur.log.push(e); applyEv(e); } }""", REPLY)
    page.wait_for_timeout(700)
    return page


def _top(page):
    page.locator("#shareBtn").click()
    page.locator("#ctx .mi", has_text=SAY[page.lang][0]).click(timeout=3000)
    page.wait_for_selector("#shareDlg[role=dialog]", timeout=3000)


def _under(page):
    b = page.locator('.racts010 [data-ra="export"]').last
    assert b.get_attribute("aria-label", timeout=3000) == SAY[page.lang][1]
    b.click()
    page.wait_for_selector("#shareDlg[role=dialog]", timeout=3000)


def _gone(page):
    page.wait_for_selector("#shareDlg", state="detached", timeout=20000)


def test_a_chat_is_exported_from_the_top(two):
    _top(two)
    assert two.evaluate("[...document.querySelectorAll('#shareDlg [name=sh_fmt]')].map(x => [x.value, x.checked])") == [["pdf", True], ["docx", False], ["html", False]]
    assert not two.is_checked("#shSteps") and two.locator("#shareDlg [name=sh_what][value=reply]").count() == 0
    two.click("#shGo")
    _gone(two)
    b = two.sent[-1]
    assert (b["chat"], b["format"], b.get("reply"), bool(b.get("steps"))) == ("t-share", "pdf", None, False)
    assert set(b["rich"]["math"]) == {"q^3", "a^2"} and all(v.startswith("<math") for v in b["rich"]["math"].values())
    dia = b["rich"]["diagrams"][GRAPH]
    assert dia["svg"].lstrip().startswith("<svg") and "نهاية" in dia["svg"] and "foreignObject" not in dia["svg"], "its words would be lost"
    assert dia["png"].startswith("data:image/png;base64,") and len(dia["png"]) > 1000
    t = two.locator("#toast, .toast").last.inner_text(timeout=3000)
    assert "Bakery.pdf" in t and SAY[two.lang][2] in t
    assert two.evaluate("document.activeElement?.id") == "shareBtn"
    assert two.errors == [], two.errors


def test_a_reply_is_exported_from_under_it(two):
    _under(two)
    assert two.is_checked("#shareDlg [name=sh_what][value=reply]")
    two.check("#shareDlg [name=sh_fmt][value=docx]", force=True)
    two.check("#shSteps", force=True)
    two.click("#shGo")
    _gone(two)
    b = two.sent[-1]
    assert (b["format"], b["reply"], b["steps"]) == ("docx", 3, True) and set(b["rich"]["math"]) == {"a^2"}


def test_by_keyboard_alone(two):
    two.locator('.racts010 [data-ra="export"]').last.focus(timeout=3000)
    two.keyboard.press("Enter")
    two.wait_for_selector("#shareDlg", timeout=3000)
    assert two.evaluate("document.querySelector('#shareDlg').contains(document.activeElement)")
    for _ in range(12):                              # the focus stays in the dialog
        two.keyboard.press("Tab")
        assert two.evaluate("document.querySelector('#shareDlg').contains(document.activeElement)")
    two.keyboard.press("Escape")
    _gone(two)
    assert two.evaluate("document.activeElement?.dataset.ra") == "export" and not two.sent
    two.keyboard.press("Enter")
    two.wait_for_selector("#shareDlg", timeout=3000)
    two.keyboard.press("Enter")
    _gone(two)
    assert len(two.sent) == 1


def test_a_failure_is_said_in_the_dialog_and_the_choices_stay(two):
    two.answer = (400, {"error": "The PDF could not be made here. Choose Word or web page instead."})
    _top(two)
    two.click("#shGo")
    two.wait_for_selector("#shareDlg [role=alert]:not(:empty)", timeout=20000)
    assert "Choose Word or web page" in two.inner_text("#shareDlg [role=alert]") and two.is_enabled("#shGo")
    two.answer = None
    two.check("#shareDlg [name=sh_fmt][value=html]", force=True)
    two.click("#shGo")
    _gone(two)
    assert [b["format"] for b in two.sent] == ["pdf", "html"]


@pytest.mark.parametrize("size", [(1280, 800), (420, 560)])
def test_the_dialog_fits_the_window(two, size):
    try:
        two.set_viewport_size({"width": size[0], "height": size[1]})
        _under(two)
        r = two.evaluate("(() => { const b = document.querySelector('#shareDlg').getBoundingClientRect(); return [b.left, b.top, innerWidth - b.right, innerHeight - b.bottom]; })()")
        assert min(r) >= 0, r
        assert two.evaluate("(() => { const d = document.querySelector('#shareDlg'); return d.scrollWidth <= d.clientWidth + 1 && getComputedStyle(d).direction; })()") == ("rtl" if two.lang == "ar" else "ltr")
    finally:
        two.keyboard.press("Escape")
        two.set_viewport_size({"width": 1280, "height": 800})


@pytest.mark.parametrize("n,fmt", [(3, "html"), (4, "zip")])
def test_a_page_is_sent_on_from_its_preview(two, n, fmt):
    d = two.tmp / "proj"
    d.mkdir(exist_ok=True)
    (d / "shop.html").write_text("<!doctype html><title>Shop</title><p>Hello</p>")
    (d / "note.md").write_text("# Note")
    _root(two, str(d))
    two.evaluate("r => openPreview(r, 'shop.html')", str(d))
    two.wait_for_selector("#pvMore:visible", timeout=10000)
    two.click("#pvMore")
    two.locator("#ctx .mi", has_text=SAY[two.lang][n]).click(timeout=3000)
    two.wait_for_function("() => true")
    two.wait_for_timeout(500)
    assert two.sent[-1] == {"root": str(d), "path": "shop.html", "format": fmt}
    two.evaluate("r => openPreview(r, 'note.md')", str(d))
    two.wait_for_timeout(500)
    two.click("#pvMore")
    assert not two.locator("#ctx .mi", has_text=SAY[two.lang][n]).count()
    two.keyboard.press("Escape")


def test_the_markdown_copy_has_no_folder_and_no_answer_that_was_taken_back(two):
    """Seen in the app: "Copy as Markdown" and "Save as a file" held "Attached files (in this chat's folder):
    /home/user/data/costs.csv" and both answers of a turn whose first one was taken back."""
    two.evaluate("""() => { S.cur.log = [{type: "user", text: "What is it?\\n\\nAttached files (in meshpool's attachments for this chat): /home/sara/x/costs.csv", i: 0},
        {type: "assistant", text: "The first try.", i: 1}, {type: "reply_superseded", i: 2}, {type: "assistant", text: "It is 10.", i: 3}, {type: "turn_end", i: 4}]; }""")
    md = two.evaluate("chatMarkdown()")
    assert "What is it?" in md and "costs.csv" in md and "It is 10." in md
    assert "/home/sara" not in md and "The first try." not in md, md


def test_a_closing_bracket_stands_where_it_belongs(two):
    """Seen in the app: KaTeX calls a closing bracket "mclose", and so did the settings' close button, so the bracket of
    f(x) in a chat, and in the picture of it for a PDF, stood in a corner of the formula."""
    two.evaluate("() => { const d = document.createElement('div'); d.id = 'fx'; colEl().appendChild(d); mdRender(d, '\\\\(f(x)+1\\\\)'); }")
    two.wait_for_selector("#fx .mclose")
    a, b = two.evaluate("['.mclose', '.mbin'].map(x => document.querySelector('#fx ' + x).getBoundingClientRect().left)")
    assert a < b and two.evaluate("getComputedStyle(document.querySelector('#fx .mclose')).position") == "static"


def test_a_pdf_gets_its_formulas_as_pictures(two):
    _top(two)
    two.click("#shGo")
    _gone(two)
    f = {x["tex"]: x for x in two.sent[-1]["rich"]["formulas"]}
    assert set(f) == {"q^3", "a^2"} and all(x["png"].startswith("data:image/png;base64,") and 5 < x["w"] < 80 for x in f.values())
