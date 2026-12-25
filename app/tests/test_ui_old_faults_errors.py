"""When something goes wrong the line says what helps, and a silent answer is not called "Writing"
(docs/plan/finance/ux/old_faults.md)."""
from __future__ import annotations

import pytest

from tests.ui_rig import rig_fixture
from tests.uiwait import wait_js

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_errors", {"MH_RECOVER_MIN": "0"})


def test_every_failed_turn_offers_what_helps(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, "Summarise this. FAULT:401")
        bad = pg.locator("#col .note.bad")
        assert bad.locator("text=Try again").count() == 1 and bad.locator("text=Open Settings").count() == 1
        wait_js(pg, "() => (document.getElementById('srAlert')?.textContent || '').includes('API key')")       # heard, not only seen
        # the next message: the first line keeps its words and loses its button, which was about the last message
        rig.say(pg, "hi there")
        assert pg.locator("#col .note.bad").count() == 2 and pg.locator("#col [data-again]").count() == 1
        assert pg.locator("#col .note.bad").nth(0).locator("[data-again]").count() == 0
        # the lines other causes make, from the events the server sends
        pg.evaluate("""() => { for (const text of ["The model returned an empty reply. Send your message again, or pick another model.",
            "Spending limit reached. Stopped at your $2.00 limit: this task has used $1.98 (Settings, Plan and billing, Spending limit per task)."])
            applyEv({type: "error", text, i: 1e6}); }""")
        empty, limit = pg.locator("#col .note.bad").nth(2), pg.locator("#col .note.bad").nth(3)
        assert empty.locator("[data-again]").count() == 1 and empty.locator("[data-pick]").count() == 1
        assert limit.locator("[data-again]").count() == 0 and "Change the limit" in limit.inner_text()
        empty.locator("[data-pick]").click()
        pg.wait_for_selector("#ctx.modelmenu")
        pg.keyboard.press("Escape")
        assert pg.errors == []


def test_an_answer_that_goes_silent_is_said_and_can_be_tried_again(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.send(pg, "Summarise this. FAULT:stall")
        wait_js(pg, "() => $('#col').innerText.includes('Here is half')")
        pg.wait_for_timeout(1200)
        assert pg.locator("#waitNote").count() == 0
        pg.evaluate("() => { S.cur.lastEvAt = Date.now() - 41000; S.cur.since = Date.now() - 60000; workTick(S.cur); }")
        note = pg.inner_text("#waitNote")
        assert "No new words for 40 s" in note and "Try again" in note, note
        pg.click("#waitNote [data-stop]")
        assert pg.errors == []


def test_change_folder_opens_beside_a_folder_that_is_gone(rig):
    d = rig.folder("Clients")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        pg.evaluate("p => { browseFolder(p); }", str(d / "Moved away" / "2026"))
        pg.wait_for_function("() => $('#fbCrumbs')?.textContent.includes('Clients')")
        assert pg.is_visible("#fbGone")
        assert pg.errors == []


def test_a_folder_moved_away_is_said_before_the_message_goes(rig):
    """The folder of an open chat was renamed on disk: the message went, every step failed, and the reply only said that
    none of the steps worked."""
    d = rig.folder("Packing")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg, d)
        rig.say(pg, "Hi there")
        d.rename(d.with_name("Packing 2025"))
        ask = rig.tools([rig.sh("echo hi > note.txt")])
        pg.fill("#input", ask)
        pg.press("#input", "Enter")
        pg.wait_for_selector(".toast:has-text('Packing was moved or deleted')")
        assert pg.input_value("#input") == ask                      # nothing was sent, and the words are kept
        assert pg.locator(".msg-user").count() == 1
        d.with_name("Packing 2025").rename(d)                       # put back: the same message goes
        rig.say(pg, ask)
        assert (d / "note.txt").exists()
        assert pg.errors == []
