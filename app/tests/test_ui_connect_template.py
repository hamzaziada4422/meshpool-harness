"""Connecting a client's template and slides in Settings (Chromium, the real page; no model is called): the box for the
template comes first on Company and brand, before the reference decks' box it was mistaken for; the page says what new
decks use; and Slide library shows the client's own files first, by name. Skipped when no Chromium can start here."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _launch, app, page  # noqa: E402,F401  (fixtures: the app, a page on it)

LIB = {"library": {"exists": True, "own": True, "env": False, "path": "/d/slide-library", "slides": 12, "templates": 0,
                   "icons": 0, "charts": 1, "builtin": {"slides": 637, "templates": 62, "icons": 299, "charts": 69}},
       "online": {"on": True, "error": "The server did not answer."}, "job": {"state": "idle"}, "picker": False,
       "sources": [{"name": "Acme slides.pptx", "kind": "pptx", "origin": "yours", "items": 12},
                   {"name": "built.pptx", "kind": "pptx", "origin": "shared", "items": 637}]}
TOPS = "ids => ids.map(i => { const e = document.querySelector(i); return e ? e.getBoundingClientRect().top : -1; })"


def _company(page, active):  # noqa: F811
    roles = [{"key": k, "label": k, "use": ""} for k in ("dk1", "dk2", "lt2", "accent1", "accent2", "accent4", "accent6")]
    prof = {"id": "acme", "name": "Acme", "footer": "", "colors": {r["key"]: "112233" for r in roles}, "has_master": True,
            "fonts": {"major": "Georgia", "minor": "Arial"}, "template_mode": "master", "follow_exactly": True,
            "sources": [{"file": "Acme template.pptx", "slides": 6}]}
    body = json.dumps({"active": active, "profiles": [prof], "styles": [], "style": None, "roles": roles})
    page.route("**/api/company", lambda route, req: route.fulfill(status=200, content_type="application/json", body=body))
    page.evaluate("() => openSettings('company')")
    page.wait_for_selector("#coDrop")


def test_the_template_box_comes_first_and_the_page_says_what_is_in_use(page):  # noqa: F811
    _company(page, "acme")
    state, drop, looks, bar = page.evaluate(TOPS, ["#coState", "#coDrop", "#coStyles", "#coBarDrop"])
    assert 0 < state < drop < looks < bar, (state, drop, looks, bar)
    said = page.inner_text("#coState")
    assert "In use for new decks: Acme" in said and "Acme template.pptx" in said, said
    # each thing is said once, and no empty box leaves a hole under the drop box
    whole = page.inner_text("#mbody")
    assert whole.count("Acme template.pptx") == 1, whole
    gap = page.evaluate("() => document.querySelector('#coToLib').closest('p').getBoundingClientRect().top - document.querySelector('#coDrop').getBoundingClientRect().bottom")
    assert gap <= 24, gap
    page.click("#coToLib")
    page.wait_for_selector("#libCard")
    page.click("#libToCo")
    page.wait_for_selector("#coDrop")
    assert page.errors == [], page.errors


def test_a_template_not_in_use_is_said_so(page):  # noqa: F811
    _company(page, None)
    assert "Not in use" in page.inner_text("#coState")


def test_the_slide_library_shows_your_own_files_first(page):  # noqa: F811
    page.route("**/api/slide-library", lambda route, req: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(LIB)))
    page.evaluate("() => openSettings('library')")
    page.wait_for_selector("#libBuilt:not([hidden])")
    mine, add, built, online = page.evaluate(TOPS, ["#libCard", "#libDrop", "#libBuilt", "#libOnline"])
    assert 0 < mine < add < built < online, (mine, add, built, online)
    said = page.inner_text("#libCard")
    assert "Acme slides.pptx" in said and "In use for new decks" in said and "built.pptx" not in said, said
    assert "Icons" not in said and "/d/slide-library" not in said, said      # no rows of zeros, the folder only on request


def test_a_search_for_template_finds_the_page_in_the_main_list(page):  # noqa: F811
    page.evaluate("() => openSettings('profile')")
    page.wait_for_selector("#mnavq")
    page.fill("#mnavq", "template")
    assert page.evaluate("() => { const b = document.querySelector('.mnav > .mgrp:not(.madv) [data-g=company]'); return !!b && !b.hidden && b.dataset.hit; }") == "company"


def test_slides_added_with_no_template_offer_their_look_in_one_click(page):  # noqa: F811
    learned = []
    ok = lambda body: lambda route, req: route.fulfill(status=200, content_type="application/json", body=json.dumps(body))  # noqa: E731
    page.route("**/api/slide-library", ok(LIB))
    page.route("**/api/slide-library/stage*", ok({"folder": "/tmp/x"}))
    page.route("**/api/company", ok({"active": None, "profiles": [], "styles": [], "roles": []}))
    page.route("**/api/upload*", ok({"path": "/up/acme.pptx"}))
    page.route("**/api/company/learn", lambda route, req: (learned.append(req.post_data_json), ok({"active": "acme"})(route, req)))
    page.evaluate("() => openSettings('library')")
    page.wait_for_selector("#libFiles", state="attached")
    page.set_input_files("#libFiles", {"name": "Acme slides.pptx", "mimeType": "application/octet-stream", "buffer": b"x"})
    page.wait_for_selector("#libLook")
    assert "Acme slides.pptx" in page.inner_text("#libRes")
    page.click("#libLook")
    page.wait_for_selector("#libRes.ok")
    assert learned == [{"paths": ["/up/acme.pptx"]}]
