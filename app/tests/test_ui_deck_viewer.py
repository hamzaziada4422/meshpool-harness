"""The deck viewer (Chromium, the real page and a real deck drawn by LibreOffice):
- a deck opens in the right pane as slides one under the other, with a slide number, "3 / 9", a thumbnail rail, and keys
  (j/k, arrows, PageUp/PageDown, Home/End, Esc);
- each slide has a footer: Sources (from the deck's signed provenance file, hostile text shown as text), Other ways to show
  this (only where slides.json has them, at most two) and Change this slide (puts "On slide N, " in the message box);
- only the slides that changed are drawn again when the deck is revised, and the scroll stays;
- one card per deck, no console or CSP errors.
Skipped when no Chromium or no LibreOffice can start here."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401
import deckfixture as DF  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")


def _home(app) -> Path:
    return Path(app["work"]).parent / "mh"


def _deck(app, name="SME lending.pptx", **kw) -> Path:
    d = Path(app["work"]) / name
    return DF.make_deck(d, **kw)


def _open(page, app, cid, name="SME lending.pptx"):
    page.evaluate("([r, p]) => openPreview(r, p, false)", [app["work"], name])
    page.wait_for_selector(".dv-s", timeout=60000)
    page.wait_for_function("() => document.querySelectorAll('.dv-fr.ok').length >= 2", timeout=60000)


@pytest.fixture()
def viewer(page, app, request):
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    cid = _code_chat(page, app["work"])
    csp = []
    page.on("console", lambda m: csp.append(m.text) if "Content Security Policy" in m.text else None)
    page.csp = csp
    return cid


# resolves once the slide scroller has held still for 5 frames in a row
_SETTLED = """() => new Promise(done => { const s = document.querySelector('.dv-scroll'); let last = -1, same = 0;
  const tick = () => { const v = s.scrollTop; same = v === last ? same + 1 : 0; last = v;
                       if (same >= 5) done(true); else requestAnimationFrame(tick); }; tick(); })"""


def test_a_thumbnail_picked_right_after_a_slide_stays_picked(page, app, viewer):  # noqa: F811
    """A click on a slide moves it to the middle 260 ms later. A thumbnail picked within those 260 ms was let go again: the deck went back."""
    _deck(app)
    DF.plant_job(_home(app), viewer, Path(app["work"]) / "SME lending.pptx")
    _open(page, app, viewer)
    page.wait_for_function("() => document.querySelector('.dv-fr img').naturalWidth > 300", timeout=20000)
    got = page.evaluate("""async () => { document.querySelector(".dv-s[data-i='4'] .dv-fr").click(); const a = DV.cur; document.querySelector(".dv-rt[data-i='6']").click();
      const b = DV.cur; await new Promise(f => setTimeout(f, 1500)); return [a, b, DV.cur]; }""")
    assert got == [4, 6, 6]


def test_a_deck_opens_as_slides_to_scroll_with_keys(page, app, viewer):  # noqa: F811
    _deck(app)
    DF.plant_job(_home(app), viewer, Path(app["work"]) / "SME lending.pptx")
    _open(page, app, viewer)
    assert page.evaluate("document.querySelectorAll('.dv-s').length") == 9
    assert page.evaluate("document.querySelectorAll('.dv-rt').length") == 9
    assert page.inner_text(".dv-count") == "1 / 9"
    assert [page.inner_text(f".dv-s[data-i='{i}'] .dv-no") for i in (0, 8)] == ["1", "9"]
    page.wait_for_function("() => document.querySelector('.dv-fr img').naturalWidth > 300", timeout=20000)      # a real picture
    page.focus(".dv-scroll")
    page.keyboard.press("j")
    page.wait_for_function("() => DV.cur === 1")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("PageDown")
    page.wait_for_function("() => DV.cur === 3")
    page.keyboard.press("k")
    page.wait_for_function("() => DV.cur === 2")
    page.keyboard.press("End")
    page.wait_for_function("() => DV.cur === 8")
    assert page.inner_text(".dv-count") == "9 / 9"
    page.keyboard.press("Home")
    page.wait_for_function("() => DV.cur === 0")
    # Home scrolls smoothly: DV.cur changes at once, the scroll lands a moment later (28px short under a loaded run)
    page.wait_for_function("() => document.querySelector('.dv-scroll').scrollTop < 10", timeout=5000)
    page.click(".dv-s[data-i='4'] .dv-fr")                                                      # a click focuses a slide
    page.wait_for_function("() => DV.cur === 4")
    page.click(".dv-rt[data-i='6']")
    page.wait_for_function("() => DV.cur === 6")
    page.keyboard.press("Escape")
    page.wait_for_function("() => document.querySelector('#pvp').hidden")
    assert page.errors == [] and page.csp == [], (page.errors, page.csp)


def test_the_width_is_remembered_and_zoom_fits(page, app, viewer):  # noqa: F811
    _deck(app)
    DF.plant_job(_home(app), viewer, Path(app["work"]) / "SME lending.pptx")
    _open(page, app, viewer)
    fit = page.evaluate("document.querySelector('.dv-fr').getBoundingClientRect().width")
    page.click(".dv-hud [aria-label='Zoom in']")
    assert page.evaluate("document.querySelector('.dv-fr').getBoundingClientRect().width") > fit * 1.2
    page.click(".dv-zl")
    assert abs(page.evaluate("document.querySelector('.dv-fr').getBoundingClientRect().width") - fit) < 2
    assert page.evaluate("typeof store('mp_pvw') !== 'undefined'")                          # the pane's own remembered width


def test_sources_come_from_the_signed_provenance_and_hostile_text_stays_text(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    hostile = "<img src=x onerror=window.__x=1>"
    facts = [{"id": "F1", "text": f"Loan book = {hostile} (Portfolio.xlsx, Book!C14)"},
             {"id": "F2", "text": "Yield = 18.4%", "url": "javascript:window.__x=2", "source": "javascript:window.__x=2"},
             {"id": "F3", "text": "Growth = 27%", "url": "https://www.example.com/news/a", "title": hostile}]
    prov = {"slides": {"2": [{"text": "$412M", "prov": "F1"}, {"text": "18.4%", "prov": "F2"}, {"text": "27%", "prov": "F3"},
                              {"text": hostile, "prov": "calc"}], "4": [{"text": "41%", "prov": "F9"}]}}
    DF.plant_job(_home(app), viewer, deck, facts=facts, prov=prov)
    _open(page, app, viewer)
    page.wait_for_selector(".dv-s[data-i='1'] .dv-b[data-a=src]")
    assert page.evaluate("document.querySelectorAll('.dv-b[data-a=src]').length") == 2       # slides 2 and 4 only
    page.click(".dv-s[data-i='1'] .dv-b[data-a=src]")
    rows = page.evaluate("[...document.querySelectorAll('.dv-s[data-i=\"1\"] .dv-src li')].map(li => li.innerText.replace(/\\s+/g, ' '))")
    assert len(rows) == 4, rows
    assert "Portfolio.xlsx, Book!C14" in rows[0] and "$412M" in rows[0]
    assert "was not recorded" in rows[1]                                                      # a javascript: link is no source
    assert "example.com" in rows[2]
    assert hostile in rows[3] or "meshpool" in rows[3]
    assert page.evaluate("document.querySelectorAll('.dv-src img, .dv-src script').length") == 0
    assert page.evaluate("document.querySelectorAll('.dv-src a[href^=javascript]').length") == 0
    assert page.evaluate("window.__x") is None
    a = page.evaluate("[...document.querySelectorAll('.dv-src a')].map(a => [a.href, a.rel, a.target])")
    assert a == [["https://www.example.com/news/a", "noopener noreferrer", "_blank"]], a
    page.click(".dv-s[data-i='3'] .dv-b[data-a=src]")
    assert "was not recorded" in page.inner_text(".dv-s[data-i='3'] .dv-more")               # an id the fact sheet lacks
    assert page.errors == [] and page.csp == []


def test_a_deck_without_a_signed_provenance_file_shows_no_sources(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    DF.plant_job(_home(app), viewer, deck, sign=False)
    _open(page, app, viewer)
    page.wait_for_timeout(500)
    assert page.evaluate("document.querySelectorAll('.dv-b[data-a=src]').length") == 0
    assert page.evaluate("document.querySelectorAll('.dv-chg').length") == 9                  # Change this slide is always there


def test_a_deck_edited_since_the_job_shows_no_sources(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    DF.plant_job(_home(app), viewer, deck)
    DF.make_deck(deck, title_suffix=" (edited)")                                               # the person changed it by hand
    _open(page, app, viewer)
    page.wait_for_timeout(500)
    assert page.evaluate("document.querySelectorAll('.dv-b[data-a=src]').length") == 0


def test_other_ways_to_show_this_only_where_slides_json_has_them(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    alts = {"3": [{"label": "A line chart"}, {"label": "A table"}, {"label": "A third"}]}
    DF.plant_job(_home(app), viewer, deck, alternatives=alts)
    _open(page, app, viewer)
    page.wait_for_selector(".dv-b[data-a=alt]")
    assert page.evaluate("[...document.querySelectorAll('.dv-b[data-a=alt]')].map(b => b.closest('.dv-s').dataset.i)") == ["2"]
    page.click(".dv-b[data-a=alt]")
    assert page.evaluate("[...document.querySelectorAll('.dv-alt')].map(b => b.textContent)") == ["A line chart", "A table"]


def test_change_this_slide_puts_the_words_in_the_message_box(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    DF.plant_job(_home(app), viewer, deck)
    _open(page, app, viewer)
    page.click(".dv-s[data-i='4'] .dv-chg")
    assert page.input_value("#input") == "On slide 5, "
    assert page.evaluate("document.activeElement.id") == "input"
    page.click(".dv-s[data-i='6'] .dv-chg")
    assert page.input_value("#input") == "On slide 7, "                                         # the words are replaced, not piled up
    assert page.evaluate("document.querySelector('#pvp').hidden") is False                    # the chat stays beside the deck


def test_a_revised_deck_redraws_only_the_slides_that_changed(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    home = _home(app)
    DF.plant_job(home, viewer, deck)
    _open(page, app, viewer)
    # every slide has its picture's address (and version); the pictures load lazily, so the ones far below the
    # screen are not drawn until scrolled to: waiting for all 9 drawn depended on the window an earlier test left
    page.wait_for_function("() => document.querySelectorAll('img.dv-img[src]').length === 9 && "
                           "[...document.querySelectorAll('img.dv-img')].every(i => i.dataset.v)", timeout=90000)
    page.evaluate("dvGo(5)")
    page.wait_for_function("() => DV.cur === 5")
    page.wait_for_timeout(900)
    page.evaluate(_SETTLED)                                                                     # the smooth scroll ended
    top = page.evaluate("document.querySelector('.dv-scroll').scrollTop")
    before = page.evaluate("[...document.querySelectorAll('.dv-img')].map(i => i.dataset.v)")
    DF.make_deck(deck, title_suffix=" (revised)")
    DF.plant_job(home, viewer, deck, job="20260102-000000-slides-demo")
    page.evaluate("([r, p]) => pvRefresh(r, [p])", [app["work"], "SME lending.pptx"])
    page.wait_for_function("(b) => document.querySelectorAll('.dv-img')[1].dataset.v !== b", arg=before[1], timeout=90000)
    after = page.evaluate("[...document.querySelectorAll('.dv-img')].map(i => i.dataset.v)")
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert changed == [1], changed                                                              # slide 2 only
    assert abs(page.evaluate("document.querySelector('.dv-scroll').scrollTop") - top) < 4 and page.evaluate("DV.cur") == 5
    page.click(".dv-jump")                                                                      # and one button leads there
    page.wait_for_function("() => DV.cur === 1 && !document.querySelector('.dv-jump')")


def test_one_card_per_deck(page, app, viewer):  # noqa: F811
    deck = _deck(app)
    DF.plant_job(_home(app), viewer, deck)
    page.evaluate("""cid => { S.cur.ready = true; S.cur.tpaths = ['SME lending.pptx'];
        [{type: 'user', text: 'make a deck', i: 0}, {type: 'assistant', text: 'Built it.', i: 1}, {type: 'turn_end', i: 2},
         {type: 'deck_preview', deck: 'SME lending.pptx', path: '/x', rel: 'SME lending.pptx', slides: 9, i: 3, images: [], checks: 'ok',
          not_checked: [], failed: 0, details: [], alternatives: {}}].forEach(applyEv);
        pvTurnCards(S.cur, foot010(), S.cur.turn); }""", viewer)
    page.wait_for_timeout(500)
    assert page.evaluate("document.querySelectorAll('.deckres010').length") == 1
    assert page.evaluate("document.querySelectorAll('.pvcards .pvcard').length") == 0
    assert page.evaluate("document.querySelectorAll('.deckprog010').length") == 0
    page.wait_for_selector(".dv-s", timeout=60000)                                             # and the deck opened beside the chat
    assert page.errors == []


def test_a_deck_build_is_a_plain_step_with_its_time(page, app, viewer):  # noqa: F811
    # 0.0.37 (owner): no progress card; the step stays in the chat and the working line keeps the time
    _fake_chat(page, "t-dv-steps")
    page.evaluate("""() => { S.cur.ready = true;
        [{type: 'user', text: 'make a deck', i: 0},
         {type: 'tool_start', id: 'tk1', name: 'mcp__meshpool-office__make_deck', mcp: true, i: 1, input: {request: 'x'}}].forEach(applyEv); }""")
    assert page.evaluate("document.querySelectorAll('#col .deckprog010').length") == 0
    assert not page.evaluate("S.cur.deckBuilding")
    page.evaluate("""() => { S.cur.working = true; S.cur.since = Date.now() - 65000; workTick(S.cur); }""")
    assert page.evaluate("document.querySelector('#working')?.previousElementSibling?.classList.contains('msg-user')")
    assert page.inner_text("#working .wt") == "Drafting slides" and page.inner_text("#working .el") != ""   # with its time


def test_source_of_reads_files_pages_cells_and_web_pages():
    from meshpool_harness.ui import deck_info as DI
    f = DI.source_of({"id": "F1", "text": "Revenue = $9M (Annual report.pdf, page 12)"})
    assert (f["kind"], f["name"], f["where"]) == ("file", "Annual report.pdf", "page 12"), f
    f = DI.source_of({"id": "F2", "text": "Cash = 4", "source_file": "Model.xlsx", "sheet": "Inputs", "cell": "C4"})
    assert (f["kind"], f["name"], f["where"]) == ("file", "Model.xlsx", "sheet Inputs, cell C4"), f
    f = DI.source_of({"id": "F3", "text": "Close = 10", "source": "https://finance.yahoo.com/quote/ABC"})
    assert (f["kind"], f["name"]) == ("web", "finance.yahoo.com"), f
    assert DI.source_of(None, "calc")["kind"] == "calc"
    assert DI.source_of({"id": "F4", "text": "Margin = 3%", "agent_asserted": True})["kind"] == "unknown"
    assert DI.source_of({"id": "F5", "text": "x", "url": "javascript:alert(1)", "source": "javascript:alert(1)"})["kind"] == "unknown"
