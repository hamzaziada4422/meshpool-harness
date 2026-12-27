"""A list that can't be read again stays, a chat's files are listed once, and a low window keeps room for the chat
(docs/plan/finance/ux/old_faults.md)."""
from __future__ import annotations

import pytest

from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_small")


def test_refresh_without_a_connection_keeps_the_models(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        pg.evaluate("() => openSettings('models')")
        pg.wait_for_selector("#sml li [data-def]")
        n = pg.locator("#sml li").count()
        # a refresh that works: the new list was drawn into the page that was about to go, and the one left was empty
        with pg.expect_response("**/api/models?refresh=1"):
            pg.click("#smr")
        pg.wait_for_timeout(1500)
        assert pg.locator("#sml li").count() == n > 1
        pg.route("**/api/models?refresh=1", lambda r: r.fulfill(json={"models": [], "favorites": [], "default": "", "error": "Could not list models."}))
        pg.click("#smr")
        pg.wait_for_selector(".toast:has-text('could not be refreshed')")
        # the message comes before the page is drawn again: wait for that, then the whole list must be there and stay
        pg.wait_for_function("n => document.querySelectorAll('#sml li').length === n", arg=n)
        pg.wait_for_timeout(500)
        assert pg.locator("#sml li").count() == n > 1
        assert pg.errors == []


def test_a_chats_own_files_are_listed_once(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, rig.tools([rig.sh("echo a,b > sales.csv")]))
        pg.evaluate("() => togglePanel('outputs', true)")
        pg.wait_for_selector("#pbody [data-open]")
        pg.wait_for_timeout(800)
        words = pg.inner_text("#pbody")
        assert words.count("sales.csv") == 1 and "A file you attached is a copy" not in words, words
        assert pg.errors == []


def test_a_low_window_keeps_half_for_the_chat(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw, 500, 350)
        rig.new(pg)
        rig.say(pg, "Hi there")
        box = "() => document.querySelector('.composer-wrap').getBoundingClientRect().height"
        assert pg.evaluate(box) <= 80
        pg.fill("#input", "a longer message with many words " * 20)
        pg.wait_for_timeout(300)
        assert pg.evaluate(box) <= 0.42 * 350                                    # it scrolls inside
        assert pg.evaluate("() => document.querySelector('#conv').clientHeight") >= 160
        assert pg.is_visible("#sendBtn") and pg.is_visible("#attBtn")


def test_a_chats_menus_hold_what_a_chat_needs(rig):
    """The menus of a chat listed the commands for a project's code and skills called $anthropic-docx, and the button named a model while the
    menu ticked Automatic (26 Dec 2026). What is not listed still works when it is typed."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        listed = "() => [...document.querySelectorAll('#pop.inline .li, #pop.inline [role=option], #pop.inline button')].map(e => e.innerText.split('\\n')[0].trim())"
        pg.click("#input")
        pg.keyboard.type("/")
        pg.wait_for_selector("#pop.inline")
        got = pg.evaluate(listed)
        assert "/new" in got and "/plan" in got and not {"/git", "/terminal", "/review", "/prs"} & set(got), got
        assert pg.evaluate("() => SLASH.some(s => s[0] === '/git')")
        pg.fill("#input", "")
        pg.keyboard.type("$")
        pg.wait_for_selector("#pop.inline")
        got = pg.evaluate(listed)
        assert got and not [x for x in got if x.startswith("$") or "nthropic" in x], got
        pg.keyboard.press("Enter")
        assert pg.input_value("#input").startswith("$")                          # the word that calls the skill is unchanged
        pg.evaluate("() => { localStorage.setItem('mp_dev', '1'); }")
        assert pg.evaluate("() => slashShown().length === SLASH.length")
        pg.evaluate("() => { localStorage.setItem('mp_dev', '0'); renderBar(); }")
        pg.click("#mPill")
        pg.wait_for_selector("#ctx")
        name = pg.inner_text("#mPill .lbl")
        assert f"Now {name}." in pg.inner_text("#ctx .mi:has-text('Automatic')")
        assert pg.errors == []
