"""Found in use, 1 January 2027, ninth round: the Tab key in a small window, in the terminal and behind a preview. Stand-ins, no network."""
import os
from pathlib import Path

import pytest
from test_ui_bugs018 import _code_chat, app, page  # noqa: F401 - fixtures

WHERE = "() => { const a = document.activeElement; return a.closest('#pvp') ? 'preview' : a.closest('.xterm') ? 'terminal' : a.closest('.scrim') ? 'window' : a.closest('#ctx') ? 'menu' : a.id || a.tagName; }"
LINE = "() => { const st = Object.values(PTY).find(x => x.wrap.isConnected), b = st.term.buffer.active, out = []; for (let i = 0; i < b.length; i++) { const l = b.getLine(i); out.push((l.isWrapped ? '' : '\\n') + l.translateToString(true)); } return out.join(''); }"        # one line also where a long folder breaks it


def _chat(page, width):  # noqa: F811
    work = Path(page.app["work"]) / "alpha"
    (work / "costs.csv").write_text("Item,EUR\nRent,900\nFood,300\n", encoding="utf-8")
    (work / "zebra_notes.txt").write_text("striped\n", encoding="utf-8")
    page.set_viewport_size({"width": width, "height": 700})
    cid = _code_chat(page, str(work))
    page.wait_for_function("id => S.cur?.id === id && S.cur.view", arg=cid)


def _preview(page):  # noqa: F811
    """A file opened from a button in the chat, with the keyboard."""
    page.evaluate("() => { const b = document.createElement('button'); b.id = 'card'; b.textContent = 'costs.csv'; b.onclick = () => openPreview(curRoot(), 'costs.csv'); document.querySelector('#col').appendChild(b); b.focus(); }")
    page.keyboard.press("Enter")
    page.wait_for_selector("#pvp table")
    page.wait_for_timeout(300)


def _tab(page, n, key="Tab"):  # noqa: F811
    out = set()
    for _ in range(n):
        page.keyboard.press(key)
        out.add(page.evaluate(WHERE))
    return out


@pytest.mark.parametrize("width", [980, 683])
def test_tab_stays_in_a_preview_that_covers_the_window(page, width):  # noqa: F811
    """Found in use 5.1-h1: Tab went on into the chat under the preview, where nothing of it could be seen."""
    _chat(page, width)
    _preview(page)
    assert _tab(page, 25) == _tab(page, 25, "Shift+Tab") == {"preview"}
    page.click("#pvMore")                                    # a menu and a window over it still have the keyboard
    page.keyboard.press("ArrowDown")
    assert page.evaluate(WHERE) == "menu"
    page.keyboard.press("Escape")
    page.evaluate("() => { openSettings('appearance'); }")
    page.wait_for_selector("#mbody .sr-t")
    assert _tab(page, 5) == {"window"}
    page.keyboard.press("Escape")
    page.wait_for_selector(".scrim", state="detached")
    page.click("#pvName")                                    # a press in the preview is no press beside it
    assert page.evaluate("PVX.open")
    page.focus("#pvClose")
    page.keyboard.press("Escape")
    page.wait_for_function("() => document.activeElement.id === 'card'")
    assert page.evaluate("[...document.querySelector('#app').children].every(x => !x.inert)") and page.errors == []


def test_beside_the_chat_the_preview_keeps_nothing(page):  # noqa: F811
    _chat(page, 981)
    _preview(page)
    assert len(_tab(page, 25)) > 3
    page.focus("#input")
    page.set_viewport_size({"width": 900, "height": 700})    # now it covers the box that was typed in
    page.wait_for_function(f"() => ({WHERE})() === 'preview'")
    page.set_viewport_size({"width": 1200, "height": 700})
    page.wait_for_function("() => !document.querySelector('#main').inert")
    page.evaluate("closePreview(true)")
    assert page.errors == []


@pytest.mark.skipif(os.name == "nt", reason="the shell typed into here is bash")
@pytest.mark.parametrize("width", [1280, 980, 683])
def test_tab_in_the_terminal_is_the_shells(page, width, monkeypatch):  # noqa: F811
    """Found in use 5.1-h11: in a small window Tab completed the name and then left the terminal, and the rest of the command went into the message."""
    _chat(page, width)
    page.evaluate("() => togglePanel('term', true)")
    page.wait_for_selector(".pty-wrap .xterm-screen", timeout=15000)
    page.wait_for_function(f"() => ({LINE})().trim().length > 0", timeout=15000)
    page.click(".pty-wrap .xterm-screen")
    page.keyboard.type("cat zeb")
    page.keyboard.press("Tab")
    page.wait_for_function(f"() => ({LINE})().includes('zebra_notes.txt')")
    assert page.evaluate(WHERE) == "terminal"
    page.keyboard.type("&& echo d$((6*7))e")
    page.keyboard.press("Enter")
    page.wait_for_function(f"() => /striped\\s+d42e/.test(({LINE})())")
    assert page.input_value("#input") == ""
    page.keyboard.press("Shift+Tab")
    assert page.evaluate(WHERE) == "terminal"
    page.keyboard.press("Control+F6")                        # the way out, on the sheet of keys too
    assert page.evaluate("document.activeElement.dataset.t") == "term"
    assert "Ctrl+F6" in page.evaluate("keysHTML()") and page.errors == []
