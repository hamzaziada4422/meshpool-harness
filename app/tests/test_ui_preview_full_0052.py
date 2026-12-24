"""Looking at a finished file properly (UXPREVIEW), in the real app in Chromium:
- a double-click or Enter shows a slide or a page over the whole window; the arrows move, Esc goes back to that slide only;
- a document has the deck's zoom, and its strip of small pages from four pages on;
- "Open in Word" (Excel, PowerPoint) is in every Office file's preview;
- "Change this slide" writes in the chat the deck came from, and in no other;
- the words of a slide or a page are there for a screen reader;
- a file that is gone says so by name.
The PDF and note tests need no LibreOffice."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401
import deckfixture as DF  # noqa: E402

office = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
DECK = "SME lending.pptx"


@pytest.fixture(scope="module")
def deck(app):  # noqa: F811
    return DF.make_deck(Path(app["work"]) / DECK, 4)


def _pdf(app, name, pages):  # noqa: F811
    from reportlab.pdfgen import canvas
    p = Path(app["work"]) / name
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for i in range(pages):
        c.setFont("Helvetica", 24)
        c.drawString(60, 760, f"Page heading {i + 1}")
        c.showPage()
    c.save()
    return name


def _open(page, app, name, ready):  # noqa: F811
    page.evaluate("([r, p]) => { openPreview(r, p); }", [app["work"], name])
    page.wait_for_selector(ready, timeout=90000)


def _open_deck(page, app):  # noqa: F811
    _open(page, app, DECK, ".dv-s")
    page.wait_for_function("() => document.querySelectorAll('.dv-fr.ok').length >= 2", timeout=90000)


SHARP = "() => { const i = document.querySelector('.pvfull .fv-img'); return !!i && i.naturalWidth >= 1600 && i.complete; }"


@office
def test_a_slide_fills_the_window_and_esc_goes_back_to_it(page, app, deck):  # noqa: F811
    _code_chat(page, app["work"])
    _open_deck(page, app)
    assert "ouble-click" in page.get_attribute(".dv-s[data-i='1'] .dv-fr", "title")
    page.evaluate("dvGo(1)")
    page.wait_for_function("() => { const r = document.querySelector('.dv-s[data-i=\"1\"] .dv-fr').getBoundingClientRect(); return r.top > 50 && !DV.moving; }")
    page.dblclick(".dv-s[data-i='1'] .dv-fr")
    page.wait_for_function(SHARP, timeout=60000)
    box = page.evaluate("(() => { const r = document.querySelector('.fv-img').getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), innerWidth, innerHeight]; })()")
    assert box[0] == box[2] or box[1] == box[3], box                                   # as large as the window lets it be
    assert page.inner_text(".fv-say b") == "2 / 4"
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => document.querySelector('.fv-say b').textContent === '3 / 4'")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    assert page.evaluate("[!document.querySelector('.pvfull'), document.querySelector('#pvp').hidden, DV.cur]") == [True, False, 2]
    page.wait_for_function("() => document.activeElement?.className === 'dv-scroll'")
    page.keyboard.press("Enter")                                                       # and from the keyboard
    page.wait_for_selector(".pvfull")
    assert page.inner_text(".fv-say b") == "3 / 4"
    page.evaluate("document.documentElement.dir = 'rtl'")                              # in Arabic the left arrow goes on
    page.keyboard.press("ArrowLeft")
    assert page.inner_text(".fv-say b") == "4 / 4"
    page.evaluate("document.documentElement.dir = 'ltr'")
    page.dblclick(".fv-img")
    assert page.evaluate("[!document.querySelector('.pvfull'), document.querySelector('#pvp').hidden]") == [True, False]
    page.keyboard.press("Escape")                                                      # now Esc closes the preview
    page.wait_for_function("() => document.querySelector('#pvp').hidden")
    assert page.errors == [], page.errors


@office
def test_the_words_of_a_slide_follow_its_picture(page, app, deck):  # noqa: F811
    _code_chat(page, app["work"])
    _open_deck(page, app)
    assert page.get_attribute(".dv-s[data-i='1'] img.dv-img", "alt") == "Slide 2: Where we are today"
    words = page.text_content(".dv-s[data-i='1'] img.dv-img + .sr")
    assert "Loan book at year end" in words and "Source: company filings" in words
    r = page.evaluate("(() => { const r = document.querySelector('.dv-s[data-i=\"1\"] .sr').getBoundingClientRect(); return [r.width, r.height]; })()")
    assert max(r) <= 1, r                                                              # read, never seen


def test_a_document_has_the_zoom_and_no_strip_for_three_pages(page, app):  # noqa: F811
    _code_chat(page, app["work"])
    _open(page, app, _pdf(app, "Three.pdf", 3), ".pv-pg")
    page.wait_for_function("() => document.querySelector('.pv-pg').naturalWidth > 0")
    assert page.evaluate("document.querySelector('#pvStrip').hidden") is True
    fit = page.evaluate("document.querySelector('.pv-pg').getBoundingClientRect().width")
    room = page.evaluate("document.querySelector('.pv-pagewrap').clientWidth")
    assert room - fit <= 34, (room, fit)                                               # Fit: the width of the pane
    page.click(".dv-hud [aria-label='Zoom in']")
    assert page.evaluate("document.querySelector('.pv-pg').getBoundingClientRect().width") > fit * 1.2
    assert page.inner_text(".dv-zl") == "125%"
    page.click(".dv-zl")
    assert abs(page.evaluate("document.querySelector('.pv-pg').getBoundingClientRect().width") - fit) < 2 and page.inner_text(".dv-zl") == "Fit"
    page.click("#pvNext")
    assert page.inner_text("#pvCount") == "2 / 3"
    assert page.get_attribute(".pv-pg", "alt") == "Page 2 of 3" and "Page heading 2" in page.text_content(".pv-pg + .sr")
    page.dblclick(".pv-pg")
    page.wait_for_function(SHARP, timeout=60000)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    assert page.inner_text("#pvCount") == "3 / 3" and page.evaluate("document.querySelector('#pvp').hidden") is False
    _open(page, app, _pdf(app, "Four.pdf", 4), "#pvThumbs .pv-th")
    assert page.evaluate("[document.querySelector('#pvStrip').hidden, document.querySelectorAll('.pv-th').length]") == [False, 4]
    assert page.errors == [], page.errors


def test_open_in_the_office_app_is_in_every_office_preview(page, app):  # noqa: F811
    _code_chat(page, app["work"])
    asked = []
    page.route("**/api/fs/open_in_office", lambda r: (asked.append(r.request.post_data_json), r.fulfill(json={"ok": True, "app": "Word"})))
    page.route("**/api/preview?*", lambda r: r.fulfill(json={"kind": "none", "state": "ready", "note": "x", "name": "x", "ext": "x"}))
    for name, label in (("Memo.docx", "Open in Word"), ("Costs.xlsx", "Open in Excel"), ("Plan.pptx", "Open in PowerPoint")):
        page.evaluate("([r, p]) => { openPreview(r, p); }", [app["work"], name])
        page.wait_for_function("t => { const b = document.querySelector('#pvNat'); return b && !b.hidden && b.title === t; }", arg=label)
    page.evaluate("([r, p]) => { openPreview(r, p); }", [app["work"], "Memo.docx"])
    page.click("#pvNat")
    page.wait_for_function("() => /Opening Memo.docx in Word/.test(document.body.innerText)")
    assert asked and asked[0]["path"] == "Memo.docx", asked
    page.evaluate("([r, p]) => { openPreview(r, p); }", [app["work"], "notes.pdf"])
    page.wait_for_function("() => document.querySelector('#pvNat').hidden")


# ---------------------------------------------------------------------------------- Change this slide, from another page
def _rows(page, rows):
    page.route("**/api/hub/artifacts", lambda r: r.fulfill(json={"artifacts": rows, "types": {}}))


def _from_artifacts(page, app, other):  # noqa: F811
    """The Artifacts page is open, with the deck in the preview; `other` is the chat that was open before it."""
    page.evaluate("id => openThread(id)", other)
    page.wait_for_function("id => S.cur && S.cur.id === id && !S.cur.stage", arg=other)
    page.fill("#input", "an unsent thought")
    page.evaluate("goPage('artifacts')")
    page.wait_for_function("() => S.view === 'page'")
    _open_deck(page, app)


@office
def test_change_this_slide_from_artifacts_goes_to_the_decks_own_chat(page, app, deck):  # noqa: F811
    mine = _code_chat(page, app["work"])
    other = _code_chat(page, str(Path(app["work"]) / "alpha"))
    _rows(page, [{"id": "a1", "name": DECK, "path": DECK, "root": app["work"], "ext": "pptx", "type": "Slides", "tint": "", "size": 1,
                  "updated": 1, "session_id": mine, "session_title": "Lending", "project_id": "", "kind": "code", "mime": ""}])
    _from_artifacts(page, app, other)
    page.evaluate("document.querySelector(\".dv-s[data-i='2'] .dv-chg\").click()")
    page.wait_for_function("id => S.cur?.id === id && document.querySelector('#input').value === 'On slide 3, '", arg=mine)
    page.wait_for_function("() => !document.querySelector('#pvp').hidden && DV.on && DV.cur === 2", timeout=60000)      # the deck beside it, on that slide
    got = page.evaluate("[document.activeElement.id, document.querySelector('#input').selectionStart, S.view]")
    assert got == ["input", len("On slide 3, "), "chat"], got
    page.evaluate("id => openThread(id)", other)
    page.wait_for_function("id => S.cur?.id === id && !S.cur.stage", arg=other)
    assert page.input_value("#input") == "an unsent thought"                          # nothing leaked into it
    assert page.errors == [], page.errors


@office
def test_change_this_slide_with_the_chat_gone_starts_one_with_the_deck(page, app, deck):  # noqa: F811
    other = _code_chat(page, str(Path(app["work"]) / "beta"))
    _rows(page, [])
    _from_artifacts(page, app, other)
    page.evaluate("document.querySelector(\".dv-s[data-i='1'] .dv-chg\").click()")
    page.wait_for_function("() => !S.cur && S.view === 'chat' && document.querySelector('#input').value.endsWith('On slide 2, ')")
    assert page.evaluate("S.attachments.map(a => [a.name, a.size > 1000])") == [[DECK, True]]
    assert page.evaluate("document.activeElement.id") == "input"
    page.evaluate("id => openThread(id)", other)
    page.wait_for_function("id => S.cur?.id === id && !S.cur.stage", arg=other)
    assert page.input_value("#input") == "an unsent thought"
    assert page.errors == [], page.errors


# ---------------------------------------------------------------------------------- a file that is gone
def test_a_file_that_is_gone_says_so_by_name(page, app):  # noqa: F811
    (Path(app["work"]) / "alpha" / "keep.txt").write_text("x")
    _code_chat(page, app["work"])
    _open(page, app, "alpha/report.md", ".pv-note.gone")
    assert page.inner_text(".pv-note.gone").split("\n")[0] == "report.md was moved, renamed or deleted."
    assert "Undo" not in page.inner_text(".pv-note.gone")
    page.evaluate("p => { S.cur.view.turns = [{n: 1, changed: [{path: p, status: 'deleted'}]}]; }", "alpha/report.md")
    _open(page, app, "alpha/report.md", ".pv-note.gone")
    page.wait_for_function("() => /Undo/.test(document.querySelector('.pv-note.gone').innerText)")
    page.click(".pv-note.gone .btn")
    page.wait_for_function("() => document.querySelector('#pvName').textContent === 'alpha' && /keep.txt/.test(document.querySelector('#pvStage').innerText)")
    assert page.errors == [], page.errors


def test_ask_for_a_change_starts_a_message_about_the_file(page):
    """The bar of the preview, as approved on 24 December 2026: Open in the Office app is the one filled button, Ask for a
    change is words alone. It writes in the message box and sends nothing."""
    page.set_viewport_size({"width": 1440, "height": 860})
    got = page.evaluate("""() => { const root = curRoot() || '/x'; const real = curRoot; window.curRoot = () => root; S.view = 'chat';
        pvShell('Board plan.pptx', 'Deck'); PVX.root = root; PVX.path = 'decks/Board plan.pptx'; pvShell('Board plan.pptx', 'Deck');
        const i = document.querySelector('#input'); i.value = ''; const b = document.querySelector('#pvAsk'), n = document.querySelector('#pvNat');
        const r = {ask: !b.hidden && b.offsetWidth > 0, nat: n.className, text: n.innerText.trim()};
        b.click(); b.click(); r.box = i.value; i.value = ''; i.dispatchEvent(new Event('input')); window.curRoot = real; closePreview(true); return r; }""")
    assert got["ask"] and "primary" in got["nat"] and got["text"] == "Open in PowerPoint", got
    assert got["box"] == "In Board plan.pptx, ", got
