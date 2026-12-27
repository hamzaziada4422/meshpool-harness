"""Pictures the agent names in a reply ("issues with image outputs"): a Markdown picture or a bare path of a picture in
the chat's folder must show as the picture, once, and keep showing the file as it is now. Each test drives the real app
(python -m meshpool_harness ui) in Chromium, as tests/test_ux018.py does, and failed before its fix. Skipped when no
Chromium can start here."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from tests.test_ui_persona019 import PNG, _png, _root
from tests.test_ux018 import _fake_chat, app, page, sync_api  # noqa: F401  (the fixtures start the real server and a browser)

pytest.importorskip("playwright.sync_api")

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect width="40" height="20" fill="#c33"/></svg>'

# Each case is drawn as its own reply; the result is every picture in it with its loaded width (0: broken or not loaded).
DRAW = """async cases => { const out = {};
    for (const [k, t] of Object.entries(cases)) { applyEv({type: 'assistant', text: t, i: 1}); out[k] = S.cur.lastAi; }
    await new Promise(r => setTimeout(r, 1200));
    const r = {}; for (const [k, el] of Object.entries(out))
      r[k] = {imgs: [...el.querySelectorAll('img.mdimg, img.rimg')].filter(i => !i.closest('[hidden]')).map(i => [i.className, i.naturalWidth]),
              text: el.textContent};
    return r; }"""


def test_pictures_in_the_forms_a_reply_writes_them_show(app, page):
    """A Markdown picture showed as its raw text when its path had a space, a title or the file:// form, and as a broken
    icon when the space was written %20 (encoded twice). An SVG chart never showed, and a bare path with an apostrophe
    in the name asked the server for "Bob&#39;s" and lost its picture."""
    w = Path(app["work"])
    (w / "out").mkdir(exist_ok=True)
    for name in ("chart.png", "my chart.png", "a&b.png", "café.png", "Bob's chart.png", "out/c.png"):
        (w / name).write_bytes(PNG)
    (w / "chart.svg").write_bytes(SVG)
    _fake_chat(page)
    _root(page, app["work"])
    cases = {
        "space": "![c](my chart.png)",
        "space_encoded": "![c](my%20chart.png)",
        "angle": "![c](<my chart.png>)",
        "title": '![c](chart.png "Monthly sales")',
        "amp": "![c](a&b.png)",
        "accent": "![c](café.png)",
        "svg": "![c](chart.svg)",
        "file_url": f"![c](file://{w}/chart.png)",
        "absolute": f"![c]({w}/chart.png)",
        "backslash": "![c](out\\c.png)",
        "bare_svg": f"Saved to {w}/chart.svg",
        "bare_apostrophe": f"Saved to {w}/Bob's chart.png",
    }
    got = page.evaluate(DRAW, cases)
    for k, v in got.items():
        assert len(v["imgs"]) == 1 and v["imgs"][0][1] > 0, (k, v)
        assert "![" not in v["text"] and "file://" not in v["text"], (k, v)
    assert page.errors == [], page.errors


def test_a_windows_folder_matches_either_separator(app, page):
    """On Windows a reply writes C:/Users/... as often as C:\\Users\\...: a path with forward slashes in a folder the
    page knows with backslashes had no button and no picture."""
    _fake_chat(page)
    got = page.evaluate("""() => { S.cur.view = Object.assign(S.cur.view || {}, {workdir: 'C:\\\\Users\\\\me\\\\proj'});
        const d = document.createElement('div');
        d.innerHTML = linkFiles(md('Saved to C:/Users/me/proj/out/chart.png and C:\\\\Users\\\\me\\\\proj\\\\out\\\\b.png\\n\\n![x](C:\\\\Users\\\\me\\\\proj\\\\out\\\\m.png)'));
        return {open: [...d.querySelectorAll('.flink:not(.rimgb)')].map(b => b.dataset.open), names: [...d.querySelectorAll('.flink:not(.rimgb)')].map(b => b.textContent),
                rimg: d.querySelectorAll('img.rimg').length, md: [...d.querySelectorAll('img.mdimg')].map(i => i.dataset.p)}; }""")
    assert got["open"] == ["out/chart.png", "out/b.png"] and got["names"] == ["chart.png", "b.png"], got
    assert got["rimg"] == 2 and got["md"] == ["out/m.png"], got
    assert page.errors == [], page.errors


def test_a_picture_named_twice_shows_once(app, page):
    """A reply with ![Sales](chart.png) that also said "Saved to <folder>/chart.png" drew the chart twice, and the large
    picture under the reply (the user asked to see it) made it three times."""
    w = Path(app["work"])
    (w / "chart.png").write_bytes(PNG)
    _fake_chat(page)
    _root(page, app["work"])
    got = page.evaluate("""async w => { applyEv({type: 'user', text: 'Make a chart and show it here in the chat', i: 0});
        applyEv({type: 'assistant', text: '![Sales](chart.png)\\n\\nSaved to ' + w + '/chart.png, also at ' + w + '/chart.png', i: 1});
        const foot = document.createElement('div'); $('#col').appendChild(foot); S.cur.tpaths = ['chart.png']; pvTurnCards(S.cur, foot, 0);
        await new Promise(r => setTimeout(r, 800));
        const vis = el => !el.closest('[hidden]');
        return {pics: [...document.querySelectorAll('#col img.mdimg, #col img.rimg, #col .pvbig img, #col .pvcard img')].filter(vis).length,
                buttons: [...S.cur.lastAi.querySelectorAll('.flink:not(.rimgb)')].length}; }""", app["work"])
    assert got == {"pics": 1, "buttons": 2}, got                   # one picture; each mention keeps its file button
    assert page.errors == [], page.errors


def test_a_missing_picture_while_the_reply_streams(app, page):
    """A picture named before its file exists: the bare path's picture was removed on its error and drawn again at every
    frame of the streaming reply (seven requests for one file, a flickering button), and a Markdown picture stayed a
    broken-image icon. Each is asked for once; the Markdown one says its name instead."""
    w = Path(app["work"])
    (w / "chart.png").write_bytes(PNG)
    _fake_chat(page)
    _root(page, app["work"])
    reqs = []
    page.on("request", lambda r: reqs.append(r.url.split("path=")[1]) if "/raw?" in r.url else None)
    got = page.evaluate("""async w => { applyEv({type: 'user', text: 'chart', i: 0});
        const parts = ['Here it is: ', w + '/later.png', ' and more', ' words', ' keep', ' coming', '\\n\\n![Revenue](missing.png) then', ' more', ' text',
                       '\\n\\n![c](chart.png) then', ' more', ' text', ' arrives'];
        let first = null;
        for (const p of parts) { applyEv({type: 'text_delta', text: p}); await new Promise(r => setTimeout(r, 150)); first ||= S.cur.live.querySelector('img[data-p="chart.png"]'); }
        const live = S.cur.live;
        applyEv({type: 'assistant', text: S.cur.liveText, i: 2}); await new Promise(r => setTimeout(r, 300));
        return {imgs: [...live.querySelectorAll('img')].filter(i => i.classList.contains('mdimg') || i.classList.contains('rimg')).map(i => [i.dataset.p, i.naturalWidth]),
                miss: [...live.querySelectorAll('.mdimgx')].map(s => s.textContent), same: first === live.querySelector('img[data-p="chart.png"]')}; }""", app["work"])
    assert got["imgs"] == [["chart.png", 900]] and got["miss"] == ["Revenue"] and got["same"], got
    n = Counter(u.split("&")[0] for u in reqs)
    assert n["later.png"] == 1 and n["missing.png"] == 1 and n["chart.png"] == 1, n
    assert page.errors == [], page.errors


def test_a_chart_saved_again_shows_the_new_picture(app, page):
    """The agent saved chart.png again in the next turn: the new reply showed the old picture, because the browser
    reuses a picture it has drawn by its address. The address now changes with the turn, for the cards under the reply too."""
    w = Path(app["work"])
    (w / "chart.png").write_bytes(_png(100, 50))
    _fake_chat(page)
    _root(page, app["work"])
    # a turn whose reply shows the chart, then a turn whose reply does not: the chart is its card under the reply
    draw = """async t => { applyEv({type: 'user', text: 'make the chart', i: t * 4}); applyEv({type: 'assistant', text: 'Here: ![c](chart.png)', i: t * 4 + 1});
        const ai = S.cur.lastAi; applyEv({type: 'user', text: 'and the notes', i: t * 4 + 2}); applyEv({type: 'assistant', text: 'Done.', i: t * 4 + 3});
        const foot = document.createElement('div'); $('#col').appendChild(foot); S.cur.tpaths = ['chart.png', 'notes.pdf']; pvTurnCards(S.cur, foot, t);
        await new Promise(r => setTimeout(r, 800));
        return [ai.querySelector('img.mdimg').naturalWidth, foot.previousElementSibling.querySelector('.pvcard img').naturalWidth]; }"""
    (w / "notes.pdf").write_bytes(b"%PDF-1.4 x")
    assert page.evaluate(draw, 1) == [100, 100]
    (w / "chart.png").write_bytes(_png(300, 50))
    assert page.evaluate(draw, 2) == [300, 300]
    assert page.errors == [], page.errors


def test_reply_pictures_are_capped_and_readable_in_dark_mode(app, page):
    """A full-page screenshot as a Markdown picture took the whole height of the chat (no height limit), and a chart with
    a clear background drawn from a bare path sat on the dark theme's fill, its black text unreadable."""
    w = Path(app["work"])
    (w / "tall.png").write_bytes(_png(400, 3000))
    _fake_chat(page)
    _root(page, app["work"])
    got = page.evaluate("""async w => { document.documentElement.dataset.theme = 'dark';
        applyEv({type: 'assistant', text: '![page](tall.png)\\n\\nSaved to ' + w + '/tall.png', i: 1});
        S.cur.lastAi.querySelector('.rimgb').hidden = false;          // the repeat is hidden: show it to read its style
        await new Promise(r => setTimeout(r, 800));
        const m = S.cur.lastAi.querySelector('img.mdimg'), r = S.cur.lastAi.querySelector('img.rimg');
        return {h: m.getBoundingClientRect().height, bg: getComputedStyle(r).backgroundColor}; }""", app["work"])
    assert 0 < got["h"] <= 520 and got["bg"] == "rgb(255, 255, 255)", got
    assert page.errors == [], page.errors
