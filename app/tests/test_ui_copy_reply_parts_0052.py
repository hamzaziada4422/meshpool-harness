"""Copy under a reply and Ctrl+C in it (B9): the parts of a reply that are drawn as buttons are still words of the reply.
A note's number and a picture on a web site were left out with the app's own controls, so a claim lost its source and a
reply that is only a picture put nothing on the clipboard. And a numbered list that is selected from its third step
keeps its numbers. Real app in Chromium, no model. Skipped without Chromium."""
from __future__ import annotations

import base64
import re

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_audit023 import app, page  # noqa: E402,F401  (the fixtures)
from test_ui_copy_reply_0052 import PNG, _copy, _open, _paste, _reply  # noqa: E402

MAP = "https://example.com/map.png"
# As ui/markdown.js (B8) draws them. Written out here, so this holds on a tree that has that file and on one that has not.
NOTE = '<sup><button type="button" class="fnref" data-fn="{0}" aria-label="Note {0}">{0}</button></sup>'
PICTURE = ('<button type="button" class="mdweb" data-src="' + MAP + '" title="This picture is on example.com. meshpool loads it only when you click.">'
           '<svg></svg><span>Store map</span><small>Load from example.com</small></button>')
NOTES = ('<div class="mdh"><p>Sales rose 8%' + NOTE.format(1) + ' and costs fell 2%' + NOTE.format(2) + '.</p><p>' + PICTURE + '</p>'
         '<section class="fnotes"><ol><li data-fnote="1"><p>Annual report.</p></li><li data-fnote="2"><p>Ledger.</p></li></ol></section></div>')
STEPS = "1. Open\n2. Click\n3. Type\n4. Save\n5. Close\n\n![Chart](a.png)\n\nDone"


def _drawn(page, html: str):
    """A finished reply that holds this HTML, so its own Copy button and the keyboard are what is tried."""
    _open(page)
    _reply(page, "x")
    page.evaluate("h => { [...document.querySelectorAll('.msg-ai')].pop().innerHTML = h; }", html)


def _allow_web_pictures(page):
    """The app's page itself loads no picture from another site (ui/server.py app_csp). This is about the copy of one
    that is there, so the rule is opened for this page only."""
    here = page.url

    def opened(route):
        r = route.fetch()
        h = {**r.headers, "content-security-policy": r.headers["content-security-policy"].replace("img-src ", "img-src https: ")}
        route.fulfill(response=r, headers=h)
    page.route(here, opened)
    page.goto(here)
    page.wait_for_function("() => typeof S === 'object' && S.settings && S.settings.ready !== undefined")


def _press_copy(page) -> dict:
    page.evaluate("async () => { await navigator.clipboard.writeText('what was there before'); document.activeElement?.blur(); }")
    page.keyboard.press("Control+C")
    page.wait_for_timeout(200)
    return _paste(page)


def _all(page) -> dict:
    page.evaluate("() => getSelection().selectAllChildren([...document.querySelectorAll('.msg-ai')].pop())")
    return _press_copy(page)


def _from_to(page, first: str, last: str) -> dict:
    """Selects from the start of one text to the end of another, as a drag does, and presses Ctrl+C."""
    page.evaluate("""([a, b]) => { const w = document.createTreeWalker([...document.querySelectorAll('.msg-ai')].pop(), 4), all = []; while (w.nextNode()) all.push(w.currentNode);
        const s = all.find(n => n.data.includes(a)), e = all.find(n => n.data.includes(b)), r = document.createRange();
        r.setStart(s, s.data.indexOf(a)); r.setEnd(e, e.data.indexOf(b) + b.length); getSelection().removeAllRanges(); getSelection().addRange(r); }""", [first, last])
    return _press_copy(page)


@pytest.mark.parametrize("how", [_copy, _all])
def test_note_numbers_and_a_web_picture_are_copied(page, how):
    _drawn(page, NOTES)
    got = how(page)
    # in plain text the number stands in brackets: "8%1" and "2%2" would be other figures
    assert got["text"] == f"Sales rose 8%[1] and costs fell 2%[2].\n\nStore map ({MAP})\n\n1. Annual report.\n2. Ledger.", got["text"]
    assert re.findall(r"<sup[^>]*>(?:<span[^>]*>)?(\d)", got["html"]) == ["1", "2"], got["html"]
    assert got["links"] == [["Store map", MAP]] and got["steps"] == ["Annual report.", "Ledger."], got
    assert got["controls"] == [] and "Load from" not in got["seen"] + got["text"], got
    assert page.errors == [], page.errors


@pytest.mark.parametrize("how", [_copy, _all])
def test_a_reply_that_is_only_a_web_picture_is_not_copied_as_nothing(page, how):
    _drawn(page, f"<p>{PICTURE}</p>")
    got = how(page)
    assert got["text"] == f"Store map ({MAP})" and got["links"] == [["Store map", MAP]], got
    assert page.errors == [], page.errors


def test_a_web_picture_the_person_has_loaded_goes_along_with_its_address(page):
    """Its pixels cannot be read (another site), so the picture was replaced by its bare name."""
    page.route("https://example.com/**", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
    _allow_web_pictures(page)
    _drawn(page, f'<p><img class="mdimg" alt="Store map" src="{MAP}"></p><p><img class="mdimg" alt="" src="{MAP}?b"></p><p><a href="https://example.com/run"><img class="mdimg" alt="passing" src="{MAP}?c"></a></p>')
    page.wait_for_function("() => [...document.querySelectorAll('.msg-ai img')].every(i => i.naturalWidth)")
    for got in (_copy(page), _all(page)):
        assert got["text"] == f"Store map ({MAP})\n\n{MAP}?b\n\npassing (https://example.com/run)", got["text"]
        assert got["pictures"] == [MAP, MAP + "?b", MAP + "?c"], got["html"]
        assert [h for _, h in got["links"]] == [MAP, MAP + "?b", "https://example.com/run"], got["html"]
    assert page.errors == [], page.errors


def test_notes_and_a_web_picture_typed_as_markdown_are_all_in_the_copy(page):
    """The same through the app's own drawing, whichever parser it has: one without notes shows [^1] as it is typed."""
    _open(page)
    _reply(page, f"Sales rose 8%[^1] and costs fell 2%[^2].\n\n![Store map]({MAP})\n\n[^1]: Annual report.\n[^2]: Ledger.")
    for got in (_copy(page), _all(page)):
        assert re.search(r"8%\[\^?1\] and costs fell 2%\[\^?2\]\.", got["text"]), got["text"]
        for want in ("Store map", "Annual report.", "Ledger."):
            assert want in got["text"] and want in got["html"], (want, got["text"])
        assert MAP in [h for _, h in got["links"]], got["html"]
    assert page.errors == [], page.errors


def test_steps_selected_from_the_middle_keep_their_numbers(page, app):
    _open(page)
    page.route("**/raw?*", lambda r: r.fulfill(status=200, content_type="image/png", body=PNG))
    _reply(page, STEPS, app["work"])
    page.wait_for_function("() => document.querySelector('.msg-ai img.mdimg')?.naturalWidth")
    got = _from_to(page, "Type", "Done")
    assert got["text"] == "3. Type\n4. Save\n5. Close\n\nChart\n\nDone", got["text"]
    assert re.search(r'<ol[^>]*\bstart="3"', got["html"]), got["html"]
    assert _from_to(page, "Open", "Done")["text"].startswith("1. Open\n2. Click\n3. Type\n")
    assert page.errors == [], page.errors


def test_steps_with_code_and_steps_in_steps_keep_their_numbers(page):
    """One list with a code block in a step and a list in another: the selection ends in the same list, or starts in the inner one."""
    code = '<div class="codewrap"><div class="codehd"><span>sh</span></div><pre><code>{}</code></pre></div>'
    _drawn(page, '<ol start="4"><li><p>Get it</p>' + code.format("git clone x") + "</li><li><p>Build it</p>" + code.format("make")
           + "</li><li>Run it<ol><li>red</li><li>green</li><li>blue</li></ol></li><li>Look</li></ol><p>" + PICTURE + "</p><ol><li>new</li></ol>")
    got = _from_to(page, "Build it", "Look")
    assert re.findall(r"^\s*(\d+\. \w+)", got["text"], re.M) == ["5. Build", "6. Run", "1. red", "2. green", "3. blue", "7. Look"], got["text"]
    assert re.findall(r'<ol(?: start="(\d+)")?', got["html"]) == ["5", ""], got["html"]
    got = _from_to(page, "green", "new")
    assert re.findall(r"^\s*(\d+\. \w+)", got["text"], re.M) == ["2. green", "3. blue", "7. Look", "1. new"], got["text"]
    assert page.errors == [], page.errors


def test_notes_in_a_table_and_a_made_picture_with_its_own_buttons(page):
    """A note's number in a cell, the same note twice, and a picture meshpool made: its Download, Edit and Try again stay behind."""
    acts = "".join(f'<button type="button" data-pic="{k}"><svg></svg><span>{k}</span></button>' for k in ("download", "edit", "again"))
    src = "data:image/png;base64," + base64.b64encode(PNG).decode()
    _drawn(page, '<table><tr><th>Item' + NOTE.format(1) + '</th><th>Sum</th></tr><tr><td>النمو</td><td>5' + NOTE.format(1) + f'</td></tr></table>'
           f'<p><span class="picbox"><img class="mdimg" alt="fox" src="{src}"><span class="picacts">{acts}</span></span></p><p>Done</p>')
    page.wait_for_function("() => [...document.querySelectorAll('.msg-ai img')].every(i => i.naturalWidth)")
    for got in (_copy(page), _all(page)):
        assert got["text"] == "Item[1]\tSum\nالنمو\t5[1]\n\nfox\n\nDone", got["text"]
        assert got["tables"] == [[["Item1", "Sum"], ["النمو", "51"]]] and len(got["pictures"]) == 1, got["html"]
        assert got["controls"] == [] and "download" not in got["html"], got["html"]
    assert page.errors == [], page.errors
