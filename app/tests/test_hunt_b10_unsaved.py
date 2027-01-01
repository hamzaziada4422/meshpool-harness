"""Found in use, 1 January 2027, tenth round: text typed in Settings or a project is not gone without a word. Stand-ins, no network.
B10_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ux018 import app, page, sync_api  # noqa: E402,F401 - fixtures

pytest.importorskip("playwright.sync_api")
ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"
ASK, KEEP, GO = ".dlg-scrim:last-of-type .dlg", ".dlg-scrim:last-of-type [data-a='0']", ".dlg-scrim:last-of-type [data-a='1']"
TEXT = "Always write prices with two decimals."


def _asked(page):  # noqa: F811
    page.wait_for_timeout(250)
    n = page.evaluate("document.querySelectorAll('.dlg-scrim').length")
    return n


def _settings(page, sec="personal", field="#paIns"):  # noqa: F811
    page.evaluate("s => openSettings(s)", sec)
    page.wait_for_selector(field)


LEAVE = {"escape": lambda p: p.keyboard.press("Escape"), "beside": lambda p: p.mouse.click(5, 5), "x": lambda p: p.click(".modal .mx"),
         "a page of the list": lambda p: p.click(".mnav [data-g='appearance'], .mnav [data-g]:not([aria-current=page])"), "a tab": lambda p: p.click("#subtabs [aria-selected=false]"),
         "ctrl+comma": lambda p: p.keyboard.press("Control+,"), "ctrl+k": lambda p: p.keyboard.press("Control+k"), "the memory page": lambda p: p.click("#paMemPage"), "the import": lambda p: p.click("#paImport")}


@pytest.mark.parametrize("how", LEAVE)
def test_settings_asks_before_typed_instructions_go(page, how):  # noqa: F811
    """Found in use 10.2-h3: three sentences in 'Instructions for every chat', Escape, and they were gone without a word."""
    _settings(page)
    page.fill("#paIns", TEXT)
    LEAVE[how](page)
    assert _asked(page) == 1, how
    if how == "escape":
        if not ARABIC:
            assert page.inner_text(ASK).startswith("Discard what you typed?")
        if os.environ.get("B10_PICS"):
            page.screenshot(path=f"{os.environ['B10_PICS']}/unsaved{'-ar' if ARABIC else ''}.png")
    page.keyboard.press("Escape")                                              # the question itself closed: stays, text kept, the keyboard in it
    assert _asked(page) == 0 and page.input_value("#paIns") == TEXT and page.evaluate("document.activeElement.id") == "paIns"
    LEAVE[how](page)
    page.wait_for_timeout(150)
    page.keyboard.press("Enter")                                               # the keyboard is on Keep writing
    assert _asked(page) == 0 and page.input_value("#paIns") == TEXT
    LEAVE[how](page)
    page.click(GO)
    page.wait_for_function("() => !document.querySelector('#paIns') || document.querySelector('#paIns').value === ''")
    assert _asked(page) == 0 and page.errors == []


@pytest.mark.parametrize("how", ["escape", "beside", "x", "a page of the list", "a tab"])
def test_nothing_changed_nothing_asked(app, page, how):  # noqa: F811
    _settings(page)
    page.fill("#paIns", TEXT)
    page.fill("#paIns", "")                                                    # typed and deleted again
    page.fill("#mnavq", "mem")                                                 # the search inside Settings is nothing to save
    page.fill("#mnavq", "")
    LEAVE[how](page)
    assert _asked(page) == 0
    page.wait_for_selector("#paIns", state="detached")
    _settings(page)
    page.fill("#paIns", TEXT + "\nSecond line")
    page.click("#paSave")
    page.wait_for_selector("#paRes.ok")
    LEAVE[how](page)
    assert _asked(page) == 0                                                   # saved
    page.wait_for_selector("#paIns", state="detached")
    _settings(page)
    assert page.input_value("#paIns") == TEXT + "\nSecond line"
    page.fill("#paIns", "")
    page.click("#paSave")
    page.wait_for_selector("#paRes.ok")
    LEAVE[how](page)
    assert _asked(page) == 0 and page.errors == []


def test_profile_asks_and_rows_that_save_by_themselves_do_not(page):  # noqa: F811
    for field in ("#pfName", "#pfAddr", "#pfLang"):
        _settings(page, "profile", field)
        page.fill(field, "Nina")
        page.keyboard.press("Escape")
        assert _asked(page) == 1, field
        page.click(GO)
        page.wait_for_selector(field, state="detached")
    _settings(page, "profile", "#pfName")
    page.fill("#pfName", "Nina")
    page.click("#pfSave")
    page.wait_for_selector("#pfRes.ok")
    page.keyboard.press("Escape")
    assert _asked(page) == 0
    page.evaluate("() => openSettings('appearance')")
    page.wait_for_selector("#mbody select")
    page.evaluate("() => { const s = document.querySelector('#mbody select'); s.selectedIndex = (s.selectedIndex + 1) % s.options.length; s.dispatchEvent(new Event('change', {bubbles: true})); }")
    page.keyboard.press("Escape")
    assert _asked(page) == 0 and page.query_selector(".modal") is None and page.errors == []


def test_the_text_window_of_a_project_asks_too(page):  # noqa: F811
    def opened(value="Answer in French"):
        page.evaluate("v => { window.__got = 'open'; editText({title: 'Project instructions', value: v}).then(v => { window.__got = v; }); }", value)
        page.wait_for_selector("#etIn")
    got = lambda: page.evaluate("window.__got")  # noqa: E731
    for leave in (LEAVE["escape"], LEAVE["beside"]):
        opened()
        leave(page)
        assert _asked(page) == 0 and got() is None                             # nothing changed
        opened()
        page.fill("#etIn", TEXT)
        leave(page)
        assert _asked(page) == 2
        page.keyboard.press("Control+Enter")                                   # answers the question (Keep writing), never saves behind it
        assert _asked(page) == 1 and got() == "open" and page.input_value("#etIn") == TEXT
        leave(page)
        page.keyboard.press("Escape")
        assert _asked(page) == 1 and got() == "open" and page.evaluate("document.activeElement.id") == "etIn"
        leave(page)
        page.click(GO)
        assert _asked(page) == 0 and got() is None
    opened()
    page.fill("#etIn", TEXT)
    page.keyboard.press("Control+Enter")
    assert _asked(page) == 0 and got() == TEXT
    opened()
    page.fill("#etIn", TEXT)
    page.click(".dlg [data-a='0']")                                            # Cancel says it by itself
    assert _asked(page) == 0 and got() is None and page.errors == []
