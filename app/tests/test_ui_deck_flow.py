"""Making a deck in the desktop app (Chromium, the real page; no model is called, events are replayed):
- one calm progress card with plain stages while the slides engine works, no internal names on screen;
- a result card with the slide strip, the deck's name and slide count, Open and Show buttons, one plain line on checks;
- "Other ways to show this" in the preview: hidden without alternatives in slides.json, up to two with them, and a
  choice asks the agent to redo that slide;
- the server side: deck_preview carries the alternatives read from slides.json.
MH_DECK_SHOTS=<folder> saves screenshots of each state (light and dark). Skipped when no Chromium can start here."""
from __future__ import annotations

import base64
import re
import json
import os
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _fake_chat, _launch, app, page  # noqa: E402,F401  (fixtures: the app, a page on it)

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
INTERNAL = ["make_deck", "revise_slides", "add_slides", "job_stage", "Deck:", "round 2", "storyline", "partner review",
            "meshpool-office", "mcp__", "MH_", "LibreOffice", "slides.json", ".json"]


def _shot(page, name):
    d = os.environ.get("MH_DECK_SHOTS")
    if d:
        Path(d).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(d) / f"{name}.png"))


def _start(page, cid="t-deck1", ask="Make a 9 slide deck on our SME lending product"):
    _fake_chat(page, cid)
    page.route("**/api/deck-preview*", lambda route, req: route.fulfill(status=200, content_type="image/png", body=PNG))
    page.evaluate("""ask => { S.cur.ready = true;
        [{type: 'user', text: ask, i: 0},
         {type: 'assistant', text: 'I will build the deck now.', i: 1},
         {type: 'tool_start', id: 'tk1', name: 'mcp__meshpool-office__make_deck', mcp: true, i: 2,
          input: {request: ask, files: ['rates.xlsx']}}].forEach(applyEv); }""", ask)


def _stage(page, text):
    page.evaluate("t => applyEv({type: 'job_stage', text: t})", text)


def _card(page):
    return page.evaluate("""() => { const c = document.querySelector('#col .deckprog010'); if (!c) return null;
        return {text: c.innerText, title: c.querySelector('.dk-title').textContent, time: c.querySelector('.dk-time').textContent,
                steps: [...c.querySelectorAll('li')].map(li => li.className + ':' + li.textContent),
                cls: c.className, n: document.querySelectorAll('#col .deckprog010').length,
                bar: c.querySelector('.dk-bar i').style.width, group: document.querySelector('#col .work')?.nextElementSibling === null}; }""")


def test_one_calm_progress_card_with_plain_stages(page):  # noqa: F811
    _start(page)
    c = _card(page)
    assert c and c["n"] == 1 and c["title"] == "Making your deck", c
    assert c["steps"][0].startswith("now:") and all(s.startswith("todo:") for s in c["steps"][1:]), c
    assert c["steps"][2] == "todo:Drawing 9 slides", c                       # the number the person asked for
    assert re.fullmatch(r"just started|.*\d.* so far", c["time"]), c       # 0.0.33: elapsed time, no estimate
    _shot(page, "1-progress-start")
    for t, want in [("Deck: planning the storyline", ["done", "now", "todo", "todo"]),
                    ("Deck: reviewers read the storyline (round 2)", ["done", "now", "todo", "todo"]),
                    ("Deck: writing 7 slides", ["done", "done", "now", "todo"]),
                    ("Deck: checking that every line reads clearly", ["done", "done", "now", "todo"]),
                    ("Deck: drawing and checking the slides", ["done", "done", "done", "now"]),
                    ("Deck: reviewers read the deck (round 1)", ["done", "done", "done", "now"]),
                    ("Deck: planning the storyline", ["done", "done", "done", "now"])]:   # a stage never goes back
        _stage(page, t)
        c = _card(page)
        assert [s.split(":")[0] for s in c["steps"]] == want, (t, c)
    assert c["steps"][2] == "done:Drawing 7 slides", c                       # the engine's own count wins
    _shot(page, "2-progress-checking")
    for bad in INTERNAL:
        assert bad not in c["text"], (bad, c["text"])
    # the working line under the composer says the plain stage, not the engine's
    page.evaluate("applyEv({type: 'job_stage', text: 'Deck: fixing 1 flagged slide'})")
    assert page.evaluate("S.cur.jobStage") == "Checking every slide"
    assert page.errors == [], page.errors


def test_the_card_ends_in_one_line_or_says_what_went_wrong(page):  # noqa: F811
    _start(page, "t-deck2")
    _stage(page, "Deck: writing 9 slides")
    page.evaluate("applyEv({type: 'tool_end', id: 'tk1', ok: true, output: 'Built deck.pptx'})")
    c = _card(page)
    assert c["title"] == "Deck built" and "done" in c["cls"] and all(s.startswith("done:") for s in c["steps"]), c
    assert page.evaluate("S.cur.deckBuilding") == 0
    _start(page, "t-deck3")
    page.evaluate("applyEv({type: 'tool_end', id: 'tk1', ok: false, output: 'Traceback (most recent call last): boom'})")
    c = _card(page)
    assert c["title"] == "The deck could not be finished" and "bad" in c["cls"], c
    assert "Traceback" not in c["text"] and "Try again" in c["text"], c["text"]
    _shot(page, "3-progress-failed")
    _start(page, "t-deck4")
    page.evaluate("applyEv({type: 'turn_end', i: 9})")                       # a Stop
    assert _card(page)["title"] == "The deck was not finished"
    assert page.errors == [], page.errors


def test_a_reopened_chat_has_no_live_card_and_no_empty_steps_group(page):  # noqa: F811
    _fake_chat(page, "t-deck5")
    page.evaluate("""() => { S.cur.ready = false;
        [{type: 'user', text: 'make a deck', i: 0},
         {type: 'tool_start', id: 'tk1', name: 'make_deck', i: 1}, {type: 'tool_end', id: 'tk1', ok: true, i: 2},
         {type: 'assistant', text: 'Done.', i: 3}, {type: 'turn_end', i: 4}].forEach(applyEv); }""")
    assert page.evaluate("document.querySelectorAll('#col .deckprog010').length") == 0
    got = page.evaluate("""() => { applyEv({type: 'user', text: 'again', i: 5}); S.cur.ready = true; applyEv({type: 'tool_start', id: 'w', name: 'bash', i: 6});
        const g = document.createElement('details'); g.className = 'work'; document.querySelector('#col').appendChild(g);
        g.innerHTML = '<summary><span class="wl"></span></summary><div class="rows"></div>'; bumpGroup(g, true);
        return getComputedStyle(g).display; }""")
    assert got == "none", "a finished group with no steps is not shown"


def _result(page, extra=None, cid="t-deck6"):
    _fake_chat(page, cid)
    page.route("**/api/deck-preview*", lambda route, req: route.fulfill(status=200, content_type="image/png", body=PNG))
    ev = {"type": "deck_preview", "deck": "SME lending.pptx", "path": "/w/SME lending.pptx", "rel": "SME lending.pptx",
          "slides": 9, "i": 3, "images": [f"job/preview/slide_0{i}.png" for i in range(1, 7)],
          "checks": "Checked the slide layout and text, and that the file opens cleanly.", "not_checked": [], "failed": 0,
          "details": [], "alternatives": {}}
    ev.update(extra or {})
    page.evaluate("""ev => { S.cur.ready = true; S.cur.view = Object.assign({}, S.cur.view, {workdir: '/w'});
        [{type: 'user', text: 'make a deck', i: 0}, {type: 'assistant', text: 'Built it.', i: 1}, {type: 'turn_end', i: 2}, ev].forEach(applyEv);
        }""", ev)
    page.wait_for_timeout(300)
    return page.evaluate("""() => { const b = document.querySelector('#col .deckres010'); if (!b) return null;
        return {head: b.querySelector('.dr-ttl b')?.textContent, count: b.querySelector('.dr-ttl span')?.textContent,
                btns: [...b.querySelectorAll('.dr-act button')].map(x => x.textContent), thumbs: b.querySelectorAll('.dr-th img').length,
                loaded: [...b.querySelectorAll('.dr-th img')].every(i => i.naturalWidth === 1), more: b.querySelector('.dr-more')?.textContent || '',
                chk: b.querySelector('.dr-chk span')?.textContent, ok: b.querySelector('.dr-chk')?.classList.contains('ok'),
                n: document.querySelectorAll('#col .deckres010').length, text: b.innerText}; }""")


def test_the_result_card_has_slides_buttons_and_one_plain_check_line(page):  # noqa: F811
    got = _result(page)
    assert got["head"] == "SME lending" and got["count"] == "9 slides", got
    assert got["btns"][0] == "Open" and len(got["btns"]) == 4, got      # Open, Open in PowerPoint, Download, Show in folder
    assert got["btns"][1].endswith("Open in PowerPoint"), got          # 0.0.35: the deck opens in the person's own app
    assert got["thumbs"] == 6 and got["loaded"] and got["more"] == "+3 more", got
    assert got["chk"] == "All 9 slides checked." and got["ok"], got
    assert got["n"] == 1
    _shot(page, "4-result-light")
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    page.wait_for_timeout(500)
    _shot(page, "5-result-dark")
    page.evaluate("document.documentElement.dataset.theme = 'light'")
    assert page.errors == [], page.errors


def test_the_check_line_names_a_slide_with_a_figure_it_could_not_trace(page):  # noqa: F811
    got = _result(page, {"failed": 1, "details": ["Slide 4: numbers without a source: 12%, 480"],
                         "checks": "Checked the slide layout. One thing to look at: numbers without a source on slide 4."}, "t-deck7")
    assert got["chk"] == "Slide 4 has a figure that could not be traced to your files." and not got["ok"], got
    _shot(page, "6-result-flagged")
    got = _result(page, {"details": ["Slide 2: numbers without a source: 3", "Slide 5: numbers without a source: 9"]}, "t-deck8")
    assert got["chk"] == "Slides 2 and 5 have figures that could not be traced to your files.", got
    got = _result(page, {"checks": "Checked that the file opens cleanly. Not checked: how the slides look when drawn in deck.pptx "
                         "(meshpool's bundled LibreOffice is not available; MH_ALLOW_SYSTEM_SOFFICE=1).",
                         "not_checked": ["how the slides look when drawn in deck.pptx (meshpool's bundled LibreOffice is not available; MH_ALLOW_SYSTEM_SOFFICE=1)"]}, "t-deck9")
    assert got["chk"] == "Checked, except how the slides look on screen." and "MH_" not in got["chk"], got
    got = _result(page, {"images": [], "why": "LibreOffice could not draw the slides"}, "t-deck10")
    assert "Pictures of the slides could not be made" in got["text"] and "LibreOffice" not in got["text"] and got["thumbs"] == 0, got
    assert page.errors == [], page.errors


def test_the_deck_name_is_escaped(page):  # noqa: F811
    got = _result(page, {"deck": "<img src=x onerror=window.__x=1>.pptx"}, "t-deck11")
    assert got["head"] == "<img src=x onerror=window.__x=1>" and page.evaluate("window.__x") is None, got


ALTS = {"3": [{"label": "A waterfall", "visual": "waterfall"}, {"label": "A bar chart", "visual": "bar"}, {"label": "A table", "visual": "table"}]}


def _open_pages_preview(page):
    page.evaluate("""() => { PVX.root = '/w'; PVX.path = 'SME lending.pptx'; pvShell('SME lending.pptx', 'Deck', null);
        const m = {kind: 'pages', pages: 4, total: 4, ext: 'pptx', mtime: 1}; PVX.m = m; pvPages(m); }""")
    page.wait_for_timeout(200)


def test_other_ways_to_show_this_is_hidden_without_data_and_offers_two_with_it(page):  # noqa: F811
    _result(page, {"alternatives": {}}, "t-deck12")
    _open_pages_preview(page)
    page.wait_for_selector(".dv-s")
    assert page.evaluate("document.querySelectorAll('.dv-b[data-a=alt]').length") == 0
    _result(page, {"alternatives": ALTS}, "t-deck13")
    _open_pages_preview(page)
    page.wait_for_selector(".dv-s")
    assert page.evaluate("[...document.querySelectorAll('.dv-b[data-a=alt]')].map(b => b.closest('.dv-s').dataset.i)") == ["2"]   # only slide 3
    page.evaluate("""() => { window.__sent = ''; sendNow = async () => { window.__sent = document.querySelector('#input').value; }; }""")
    page.click(".dv-b[data-a=alt]")
    labs = page.evaluate("[...document.querySelectorAll('.dv-s[data-i=\"2\"] .dv-alt')].map(b => b.textContent)")
    assert labs == ["A waterfall", "A bar chart"], labs                              # at most two
    _shot(page, "7-preview-alternatives")
    page.click(".dv-alt:nth-of-type(2)")
    msg = page.evaluate("window.__sent")
    assert msg == "On slide 3, show this as a bar chart instead.", msg
    assert page.errors == [], page.errors


def test_the_request_the_choice_sends_is_a_deck_revision():
    from meshpool_harness.office_intent import deck_followup
    assert deck_followup("On slide 3, show this as a bar chart instead.", "/w/deck.pptx")


def test_slide_alternatives_come_from_slides_json(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setattr(OJ, "scratch_root", lambda scope="": tmp_path)
    job = tmp_path / "20261204-1-slides-a"
    job.mkdir()
    (job / "slides.json").write_text(json.dumps([
        {"id": 1, "title": "Cover"},
        {"id": 2, "title": "Mix", "alternatives": [{"visual": "stacked_bar", "label": "stacked bar"}, "waterfall", "table", {"visual": "stacked_bar"}]},
        {"id": 3, "title": "x", "alternatives": "nope"}]))
    got = OJ.slide_alternatives("c", job.name)
    assert got == {"2": [{"label": "Stacked bar", "visual": "stacked_bar"}, {"label": "Waterfall", "visual": "waterfall"}]}, got
    assert OJ.slide_alternatives("c", "missing") == {} and OJ.slide_alternatives("c", "../x") == {}
    (job / "slides.json").write_text("{not json")
    assert OJ.slide_alternatives("c", job.name) == {}


def test_the_card_waits_while_the_person_is_asked_and_goes_on_after(page):  # noqa: F811
    _start(page, "t-deck14")
    page.evaluate("applyEv({type: 'approval', id: 'a1', tool: 'make_deck', i: 5})")
    assert "waiting for your OK" in _card(page)["time"]
    page.wait_for_timeout(1300)
    assert "waiting for your OK" in _card(page)["time"], "the clock does not overwrite the wait"
    _stage(page, "Deck: starting")
    page.wait_for_timeout(1200)
    t_ = _card(page)["time"]                                                # the clock again: elapsed, no estimate
    assert re.fullmatch(r"just started|.*\d.* so far", t_), t_
