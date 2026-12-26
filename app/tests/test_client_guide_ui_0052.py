"""The guide on a service's card while meshpool has no shared client for it (G11): numbered steps with pictures, in the
language of the interface, the developer console one click away and the redirect address ready to copy. Before, the card
held one long English sentence and an address to select by hand. The copy button carries data-copy.
A real app (no model, no real service) driven by Playwright; skipped where no Chromium starts."""
from __future__ import annotations

import pytest
from f1_support import App, new_page, shot, sync_api

SERVICES = ["google-gmail", "google-calendar", "google-drive", "slack", "hubspot", "box", "docusign", "mailchimp",
            "crunchbase", "lseg", "pitchbook", "asana"]
PORT = {"en": 20521, "ar": 20522}


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    app = App(tmp_path_factory.mktemp("guide"), PORT[request.param], None, base_url="http://127.0.0.1:9/v1",
              extra_env={"MH_TEST_UI_LANG": request.param})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.lang = request.param
        pg.context.grant_permissions(["clipboard-read", "clipboard-write"])
        pg.evaluate("() => openSettings('connectors')")
        pg.wait_for_selector("#cnl > li[data-id='slack']", timeout=20000)
        pg.locator("#cnl > li[data-id='slack']").scroll_into_view_if_needed()
        shot(pg, f"guide-{request.param}")
        yield pg
        b.close()
    app.stop()


@pytest.mark.parametrize("cid", SERVICES)
def test_the_card_has_steps_with_pictures_and_a_link(page, cid):
    li = page.locator(f"#cnl > li[data-id='{cid}']")
    li.scroll_into_view_if_needed()
    steps = li.locator("ol > li")
    assert steps.count() >= 3, f"no numbered steps, only: {li.locator('small').nth(1).inner_text()[:90]!r}"
    assert li.locator("ol svg, ol img").count() >= 1, "no picture in the steps"
    assert li.locator("a[href^='https://']").count() >= 1, "no link to the page where the client is made"
    if page.lang == "ar":
        assert any("\u0600" <= ch <= "\u06ff" for ch in steps.first.text_content()), "the steps are in English"


def test_the_redirect_address_is_copied_with_one_click(page):
    li = page.locator("#cnl > li[data-id='slack']")
    want = page.evaluate("() => location.origin + '/oauth/callback'")
    li.locator("[data-setup]").click()                       # the guide opens on its card, one card at a time
    btn = li.locator("[data-copy]")
    assert btn.count() == 1, "the redirect address has to be selected by hand"
    btn.scroll_into_view_if_needed()
    btn.click()
    page.wait_for_function("(w) => navigator.clipboard.readText().then(x => x === w)", arg=want, timeout=5000)


# ---------- the whole way, as a person does it, against stand-ins --------------------------------------------------------

def _set_up(page, cid: str):
    li = page.locator(f"#cnl > li[data-id='{cid}']")
    li.scroll_into_view_if_needed()
    if li.locator("form.cguide").is_hidden():
        li.locator("[data-setup]").first.click()
    return li


def test_odoo_is_set_up_from_its_card(page):
    from mock_site_apps import Odoo
    o = Odoo()
    try:
        li = _set_up(page, "odoo")
        shot(page, f"odoo-{page.lang}")
        li.locator("[data-f=address]").fill(o.base + "/web#home")
        li.locator("[data-f=login]").fill(Odoo.LOGIN)
        li.locator("form button.primary").click()                # the key is missing: said here, nothing sent
        assert li.locator(".res").inner_text() and not o.calls
        li.locator("[data-f=key]").fill("wrong")
        li.locator("[data-f=key]").press("Enter")
        page.wait_for_selector("#cnl > li[data-id='odoo'] .res.bad:has-text('Custom')", timeout=20000)
        said = li.locator(".res").inner_text()
        assert ("لم يقبل" in said) if page.lang == "ar" else ("did not accept" in said)
        li.locator("[data-f=key]").fill(Odoo.KEY)
        li.locator("form button.primary").click()
        page.wait_for_selector("#cnl > li[data-id='odoo'] [data-off]", timeout=20000)
        assert not page.errors
    finally:
        o.stop()


def test_an_app_that_needs_a_client_is_set_up_from_its_card(page):
    """Added by address, so it can be a stand-in: the guide opens by itself, the client is pasted, the browser signs in."""
    from mock_signin_provider import Provider
    p = Provider()
    p.add_client("their-own-id", [page.evaluate("() => location.origin.replace('127.0.0.1', 'localhost') + '/oauth/callback'")])
    try:
        page.locator("#cxName").fill("Desk")
        page.locator("#cxUrl").fill(p.base + "/mcp")
        page.locator("#cxAdd").click()
        page.wait_for_selector("#cnl > li[data-id='x-desk'] form.cguide:not([hidden])", timeout=30000)
        li = page.locator("#cnl > li[data-id='x-desk']")
        shot(page, f"desk-{page.lang}")
        li.locator("[data-lh]").click()                          # this service takes only the localhost spelling
        li.locator("[data-f=client_id]").fill("their-own-id")
        with page.expect_response(lambda r: r.url.endswith("/api/connectors") and r.request.method == "POST", timeout=40000):
            li.locator("form button.primary").click()            # the sign-in page opens by itself, in the browser or in meshpool
        page.wait_for_function("""async () => (await api('/api/connectors')).connectors.find(c => c.id === 'x-desk').connected""", timeout=40000)
        page.wait_for_timeout(500)
        page.evaluate("() => openSettings('connectors')")        # the Browser panel takes the place of Settings when it is used
        page.wait_for_selector("#cnl > li[data-id='x-desk'] [data-off]", timeout=20000)
        assert not page.errors
    finally:
        p.stop()
