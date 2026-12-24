"""Connecting Outlook from the home card, as a person does it (six people, December 2026): the code stood at the top of a
list of 64 apps, the sign-in page covered it, and a failure showed the shell's own words. Now the app is alone on the
page, its own row says what happens, the code is on screen before the page is opened and stays above it, and X on the
sign-in page does what Done does. Real app, stand-in for npx, no Microsoft; skipped where no Chromium starts."""
from __future__ import annotations

import json
import os
import re

import pytest
from f1_support import App, new_page, shot, sync_api

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in for npx is a script with a shebang")
PORT = {"en": 21080, "ar": 21081}
CODE = "ABCD-1234"
NPX = """#!/usr/bin/env python3
import os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
if "--login" in sys.argv:
    if os.path.exists(here + "/broken"):
        print("sh: 1: ms-365-mcp-server: not found", flush=True); sys.exit(127)
    time.sleep(1.5)
    print("To sign in, use a web browser to open the page https://microsoft.com/devicelogin and enter the code ABCD-1234 to authenticate.", flush=True)
    while not os.path.exists(here + "/done"): time.sleep(0.2)
"""
ROW = "#cnl > li[data-id='microsoft-365']"
SAID = {"en": {"start": "Starting the Microsoft sign-in...", "bad": "Outlook sign-in could not start. Try again.",
               "again": "Try again", "ok": "Connected to Outlook", "home": "Outlook is connected"},
        "ar": {"start": "جارٍ بدء تسجيل الدخول إلى Microsoft", "bad": "تعذّر بدء تسجيل الدخول إلى Outlook. حاول مجددًا.",
               "again": "حاول مجددًا", "ok": "تم الاتصال بـ Outlook", "home": "تم الاتصال بـ Outlook"}}


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("connect")
    (tmp / "bin").mkdir()
    (tmp / "bin" / "npx").write_text(NPX)
    (tmp / "bin" / "npx").chmod(0o755)
    app = App(tmp, PORT[request.param], None, base_url="http://127.0.0.1:9/v1",
              extra_env={"MH_UI_LANG": request.param, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        pg.lang, pg.said, pg.bin, pg.app = request.param, SAID[request.param], tmp / "bin", app
        pg.context.grant_permissions(["clipboard-read", "clipboard-write"])
        pg.opened = []

        def open_url(route):                                 # no default browser: the page shows in the Browser panel
            pg.opened.append(route.request.post_data_json["url"])
            route.fulfill(json={"ok": True, "inapp": True})
        pg.route("**/api/open-url", open_url)
        yield pg
        b.close()
    app.stop()


def _home_card(page):
    page.evaluate("() => { closeSettings(); newThread(); }")
    page.wait_for_selector(".setupcard[data-card=mail] [data-do]", timeout=20000)
    page.click(".setupcard[data-card=mail] [data-do]")
    page.wait_for_selector(ROW, timeout=20000)


def test_a_failed_start_is_said_on_the_row_in_plain_words(page):
    (page.bin / "broken").write_text("")
    _home_card(page)
    rows = page.locator("#cnl > li:visible")
    assert rows.count() == 1, f"{rows.count()} apps are shown, not only Outlook"
    assert "Outlook" in page.locator(ROW + " b").first.inner_text() and page.input_value("#cnq") == "Outlook"
    page.wait_for_selector(ROW + " .cnst .bad", timeout=20000)
    said = page.locator(ROW + " .cnst").inner_text()
    shot(page, f"row-failed-{page.lang}")
    assert page.said["bad"] in said and page.said["again"] in said
    assert "not found" not in page.inner_text(".modal") and "ms-365" not in page.inner_text(".modal")
    assert "ms-365-mcp-server: not found" in (page.app.tmp / "ui.log").read_text()      # the exact words are in the log
    assert page.evaluate("() => !!document.activeElement.closest('.cnst')"), "Try again is not where the keyboard is"
    (page.bin / "broken").unlink()


def test_the_code_comes_first_and_stays_above_the_page(page):
    page.locator(ROW + " [data-cnagain]").press("Enter")
    page.wait_for_function("(w) => document.querySelector('#cnl .cnst')?.closest('ul').innerText.includes(w)", arg=page.said["start"], timeout=5000)
    code = page.wait_for_selector(ROW + " .ucode", timeout=20000)
    shot(page, f"row-code-{page.lang}")
    assert code.inner_text() == CODE and not page.opened, "the page was opened before the code was on screen"
    assert float(code.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")) >= 20
    page.click(ROW + " [data-cncopy]")
    page.wait_for_function("(c) => navigator.clipboard.readText().then(x => x === c)", arg=CODE, timeout=5000)
    page.click(ROW + " [data-cnpage]")
    page.wait_for_selector("#bCode .ucode", timeout=10000)
    assert page.opened == ["https://microsoft.com/devicelogin"]
    assert not page.query_selector(".modal") and page.inner_text("#bCode .ucode") == CODE
    top = page.evaluate("() => [document.querySelector('#bCode').getBoundingClientRect().bottom, document.querySelector('#bStage').getBoundingClientRect().top]")
    assert top[0] <= top[1]
    page.wait_for_timeout(400)
    shot(page, f"panel-code-{page.lang}")


def test_x_on_the_sign_in_page_goes_back_to_the_app(page):
    page.evaluate("() => { S.panelWas = 'browser'; }")
    page.click("#pclose")
    page.wait_for_selector(ROW + " .ucode", timeout=10000)
    assert page.locator("#cnl > li:visible").count() == 1
    assert page.evaluate("() => [S.panel || '', S.panelWas || '', BRW.src]") == ["", "", "chat"]


def test_when_it_is_done_the_row_and_the_home_card_say_so(page):
    page.click(ROW + " [data-cnpage]")
    page.wait_for_selector("#bCode .ucode", timeout=10000)
    (page.bin / "done").write_text("")
    page.wait_for_selector(ROW + " .cnst .ok", timeout=30000)          # the page closes by itself
    shot(page, f"row-done-{page.lang}")
    assert page.said["ok"] in page.inner_text(ROW + " .cnst") and page.query_selector(ROW + " [data-off]")
    assert not page.query_selector("#bStage")
    page.evaluate("() => { closeSettings(); newThread(); }")
    page.wait_for_selector(".setupcard[data-card=mail]", timeout=10000)
    shot(page, f"home-done-{page.lang}")
    assert page.said["home"] in page.inner_text(".setupcard[data-card=mail]")
    assert not page.query_selector(".setupcard[data-card=mail] [data-do]")
    assert not page.errors


def test_the_whole_list_puts_direct_sign_ins_first_and_names_its_buttons(page):
    page.evaluate("() => openSettings('connectors')")
    page.wait_for_selector("#cnl > li[data-id='google-gmail']", timeout=20000)
    ids = page.eval_on_selector_all("#cnl > li", "l => l.map(x => x.dataset.id)")
    it = [i for i in ("google-gmail", "google-calendar", "google-drive") if i in ids]
    assert len(it) == 3 and max(ids.index(i) for i in ("gitlab", "linear", "notion")) < min(ids.index(i) for i in it)
    words = "يحتاج إلى إعداد" if page.lang == "ar" else "Needs setup by your IT person"
    assert all(words in page.locator(f"#cnl > li[data-id='{i}']").inner_text() for i in it)
    names = page.eval_on_selector_all("#cnl > li button.btn.primary:not(.cguide button)", "l => l.map(x => x.getAttribute('aria-label') || x.textContent)")
    assert len(names) == len(set(names)) and any("GitLab" in n for n in names), "buttons share a name"
    if page.lang == "ar":
        bare = page.eval_on_selector_all("#cnl > li .tg small:first-of-type", r"l => l.map(x => x.textContent).filter(t => !/[\u0600-\u06ff]/.test(t))")
        assert not bare, f"still in English: {bare[:3]}"
        assert re.search("[\u0600-\u06ff]", page.inner_text("#cnl > li[data-id='gitlab'] button"))


def test_tab_goes_from_set_up_into_the_guide(page):
    go = page.locator("#cnl > li[data-id='google-gmail'] [data-main]")
    go.focus()
    go.press("Enter")
    page.keyboard.press("Tab")
    assert page.evaluate("() => document.activeElement.closest('form.cguide')?.dataset.cg") == "google-gmail"
    page.set_viewport_size({"width": 700, "height": 800})
    page.wait_for_timeout(300)
    shot(page, f"guide-small-{page.lang}")
    pics = page.locator("form.cguide:not([hidden]) .cgpic")
    assert pics.count() >= 3 and pics.first.is_visible(), "the pictures are gone in a small window"
    assert page.evaluate("() => { const m = document.querySelector('.modal'); return m.scrollWidth <= m.clientWidth + 1; }")
    page.set_viewport_size({"width": 1280, "height": 800})


def test_the_keyboard_stays_on_shopify_when_it_connects(page):
    page.locator("#cnl > li[data-id='shopify'] [data-main]").click()
    f = page.locator("form[data-cg='shopify']")
    for i in range(f.locator("input").count()):
        f.locator("input").nth(i).fill("shop.example.com" if i == 0 else "k")
    rows = page.evaluate("async () => (await api('/api/connectors')).connectors")
    for r in rows:
        if r["id"] == "shopify":
            r.update(connected=True, enabled=True)
    page.route("**/api/connectors", lambda r: r.fulfill(body=json.dumps({"connectors": rows}), content_type="application/json"))
    f.locator("button.primary").press("Enter")
    page.wait_for_selector("#cnl > li[data-id='shopify'] [data-off]", timeout=10000)
    page.wait_for_timeout(200)
    page.unroute("**/api/connectors")
    assert page.evaluate("() => document.activeElement.closest('#cnl > li')?.dataset.id") == "shopify"
    assert not page.errors
