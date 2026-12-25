"""The message box is always ready to type in, and a folder taken away in Settings is really away
(docs/plan/finance/ux/old_faults.md)."""
from __future__ import annotations

import pytest

from tests.ui_rig import rig_fixture
from tests.uiwait import wait_js

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_box")
HERE = "() => document.activeElement?.id || document.activeElement?.tagName"


def _typed(pg, text="Summarise my notes"):
    pg.wait_for_timeout(250)
    pg.keyboard.type(text)
    got = pg.input_value("#input")
    pg.fill("#input", "")
    assert got == text, (pg.evaluate(HERE), got)


def test_typing_goes_to_the_box_after_every_choice_beside_it(rig):
    d = rig.folder("Bakery")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        pg.click("#attBtn")
        pg.wait_for_selector("#ctx")
        pg.keyboard.press("Escape")
        _typed(pg)
        # plan first on, then off by its chip
        pg.click("#attBtn")
        pg.click("#ctx .mi:has-text('Plan first')")
        pg.wait_for_selector("#planChip")
        _typed(pg)
        pg.click("#planChip")
        pg.wait_for_selector("#planChip", state="detached")
        _typed(pg)
        # a folder: chosen, and the dialog closed without a choice
        for button in ("0", "1"):
            pg.evaluate("p => { store('fb_last', p); }", str(d))
            pg.click("#attBtn")
            pg.click("#ctx .mi:has-text('folder')")
            pg.wait_for_selector(".dlg.fb #fbList")
            pg.wait_for_function("() => $('#fbCrumbs').textContent.includes('Bakery')")
            pg.click(f".dlg.fb [data-a='{button}']")
            _typed(pg)
        assert pg.evaluate("() => S.draft.project") == str(d)
        assert pg.errors == []


def test_esc_after_a_menu_beside_the_box_closes_the_panel_and_not_the_job(rig):
    """Esc in a menu must leave the keyboard on its button: from the message box the next Esc would stop the job."""
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, "hi there")
        pg.evaluate("() => { window.stops = 0; stopNow = async () => { window.stops++; }; const o = cfg; cfg = () => Object.assign(o(), {busy: true}); }")
        pg.click("#panelBtn")
        pg.click("#attBtn")
        pg.wait_for_selector("#ctx")
        pg.keyboard.press("Escape")
        pg.keyboard.press("Escape")
        assert pg.evaluate("() => [S.panel, window.stops]") == [None, 0]
        pg.focus("#attBtn")
        _typed(pg, "Now write")
        pg.evaluate("() => document.activeElement.blur()")
        _typed(pg, "Now write")


def test_typing_goes_to_the_box_after_a_chat_is_opened_from_the_list(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        cid = rig.say(pg, "hi there")
        for how in ("click", "Enter"):
            pg.evaluate("() => { newThread(); }")
            row = pg.locator(f".th[data-id='{cid}']")
            row.click() if how == "click" else (row.focus(), pg.keyboard.press("Enter"))
            wait_js(pg, "id => S.cur?.id === id", cid)
            _typed(pg, "And the second page?")


def test_a_folder_taken_away_in_settings_is_away_until_undo(rig):
    d = rig.folder("Work docs")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        pg.evaluate("async p => { const r = await post('/api/projects', {action: 'add', path: p, project: true}); await loadProjects(); await loadPj(); rememberWhere({pid: r.pid}); newThread(); }", str(d))
        assert pg.evaluate("() => curRoot()") == str(d)
        pg.evaluate("() => { openSettings('permissions'); }")
        pg.click(f"[data-rmp='{d}']")
        pg.wait_for_selector("#toasts .toast >> text=Your files are not touched")
        assert pg.evaluate("() => curRoot()") == "" and pg.locator(f"[data-rmp='{d}']").count() == 0
        pg.evaluate("() => { closeSettings(); newThread(); }")
        assert pg.evaluate("() => curRoot()") == "" and d.is_dir()
        pg.click("#toasts .toast >> text=Undo")
        wait_js(pg, "p => S.projects.some(x => x.path === p) && curRoot() === p", str(d))
        assert pg.errors == []
