"""Plugins page (0.0.43). It leads with bundles, each with its own switch; connected services carry theirs; a service
to connect starts its sign-in at once; single skills are one summary line on the first view and a list with switches
under Skills (before, the first six of 160 skills filled "Your plugins", each with the same grey letter).
A real app (no model) driven by Playwright; skipped where no Chromium starts."""
from __future__ import annotations

import json
import socket

import pytest

from f1_support import App, new_page, sync_api


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("plg43"), _free_port(), None, base_url="http://127.0.0.1:9/v1")
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.app = app
        yield pg
        b.close()
    app.stop()


def _open(pg, tab="all"):
    pg.evaluate("(t) => { G.plg = null; G.plgAll = false; G.q.plugins = ''; G.tab.plugins = t; goPage('plugins'); }", tab)
    pg.wait_for_selector(".gbar", timeout=20000)
    pg.wait_for_timeout(300)


def test_bundles_lead_with_their_own_switch(page):
    _open(page)
    cards = page.locator(".pbcard")
    assert cards.count() >= 3
    assert page.locator(".gsub").first.inner_text() == "Bundles"
    sales = page.locator(".pbcard[data-k='pb:sales']")
    assert sales.locator("input[data-pb]").is_checked()
    assert "skills" in sales.inner_text()
    # off here, and the server agrees; then back on
    sales.locator(".switch").click()
    page.wait_for_function("() => G.plg && G.plg.catalog.find(g => g.id === 'sales').enabled === false", timeout=15000)
    assert not page.app.api("/api/plugins")["catalog"][[g["id"] for g in page.app.api("/api/plugins")["catalog"]].index("sales")]["enabled"]
    page.locator(".pbcard[data-k='pb:sales'] .switch").click()
    page.wait_for_function("() => G.plg.catalog.find(g => g.id === 'sales').enabled === true", timeout=15000)
    assert not page.errors


def test_first_view_sums_up_skills_instead_of_listing_them(page):
    _open(page)
    assert page.locator(".prow[data-k^='skill:']").count() == 0
    s = page.locator("#plSkills")
    assert " skills on" in s.inner_text()
    s.click()
    page.wait_for_selector(".prow[data-k^='skill:']")
    assert page.evaluate("() => G.tab.plugins") == "skills"
    assert 0 < page.locator(".prow[data-k^='skill:']").count() <= 30      # a screenful first
    if page.locator("#plAll").count():
        page.click("#plAll")
        assert page.locator(".prow[data-k^='skill:']").count() > 30


def test_a_skill_switch_turns_it_off_and_on(page):
    _open(page, "skills")
    row = page.locator(".prow[data-k^='skill:']").first
    sid = row.get_attribute("data-k").split(":", 1)[1]
    row.locator(".switch").click()
    page.wait_for_function("(id) => S.skills.find(s => s.id === id).enabled === false", arg=sid, timeout=15000)
    page.locator(f".prow[data-k='skill:{sid}'] .switch").click()
    page.wait_for_function("(id) => S.skills.find(s => s.id === id).enabled === true", arg=sid, timeout=15000)


def test_connect_goes_straight_to_the_sign_in(page):
    sent = []

    def grab(route):
        if route.request.method == "POST":
            sent.append(json.loads(route.request.post_data or "{}"))
            return route.fulfill(status=400, content_type="application/json", body=json.dumps({"error": "offline in this test"}))
        return route.continue_()

    page.route("**/api/connectors", grab)
    try:
        _open(page)
        card = page.locator(".pcard[data-conn]").first
        cid = card.get_attribute("data-conn")
        card.click()
        page.wait_for_selector(f".modal #cnl > li[data-id='{cid}']", timeout=10000)
        ok = False
        for _ in range(50):          # one click: its sign-in was asked for; or its first field (a client ID) has the cursor
            ok = any(b.get("action") == "connect" and b.get("id") == cid for b in sent) or page.evaluate(
                "(id) => !!document.activeElement.closest(`#cnl > li[data-id='${id}']`)", cid)
            if ok:
                break
            page.wait_for_timeout(100)
        assert ok
        # a service that signs in with one click starts at once
        page.keyboard.press("Escape")
        oauth = page.evaluate("() => (G.plg.conns.find(c => !c.connected && c.auth === 'oauth' && !c.needs_client) || {}).id")
        if oauth:
            page.evaluate("() => { G.plgMoreAll = true; G.tab.plugins = 'connectors'; goPage('plugins'); }")
            page.wait_for_selector(f".pcard[data-conn='{oauth}']", timeout=10000)
            page.click(f".pcard[data-conn='{oauth}']")
            for _ in range(50):
                if any(b.get("action") == "connect" and b.get("id") == oauth for b in sent):
                    break
                page.wait_for_timeout(100)
            assert {"action": "connect", "id": oauth} in [{k: b.get(k) for k in ("action", "id")} for b in sent]
    finally:
        page.unroute("**/api/connectors")
        page.keyboard.press("Escape")


def test_search_reaches_bundles_and_skills(page):
    _open(page)
    page.fill("#gq", "legal")
    page.wait_for_timeout(500)
    assert page.locator(".pbcard[data-k='pb:legal']").count() == 1
    assert page.locator(".pbcard").count() < 4
