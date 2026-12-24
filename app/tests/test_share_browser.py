"""G6: the exported files as the other person meets them, opened from the disk in a browser with no internet. The
contract is in test_share_export.py and test_share_page.py. Skipped when no Chromium can start here."""
from __future__ import annotations

import io
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
pytest.importorskip("playwright.sync_api")

from f1_support import sync_api  # noqa: E402
from share_support import ask, chat, down, png  # noqa: E402,F401
from test_share_export import ARABIC, BAD, one, save  # noqa: E402
from test_share_page import SHOP, _ask, _write, site  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

WIDE = "| " + " | ".join(f"Column number {i}" for i in range(12)) + " |\n|" + "---|" * 12 + "\n| " + " | ".join("value" * 3 for _ in range(12)) + " |\n"


@pytest.fixture(scope="module")
def chromium():
    exe = os.environ.get("MH_TEST_CHROMIUM") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch(**({"executable_path": exe, "args": ["--no-sandbox"]} if exe else {}))
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium for Playwright here: {e}")
        yield b
        b.close()


def _open(chromium, path, **kw):
    pg = chromium.new_context(offline=True, **kw).new_page()
    pg.asked = []
    pg.on("request", lambda r: pg.asked.append(r.url))
    pg.goto(Path(path).as_uri())
    pg.wait_for_timeout(400)
    return pg


@pytest.mark.parametrize("text", [BAD, ARABIC, WIDE, "a" * 400 + "\n\n```\n" + "x" * 500 + "\n```"])
def test_a_chat_opens_reads_and_prints(A, ask, chromium, text):  # noqa: F811
    import pypdf
    path = save(ask, one(A, text), "html")["path"]
    for w, scheme in ((1280, "light"), (380, "dark")):
        pg = _open(chromium, path, viewport={"width": w, "height": 800}, color_scheme=scheme)
        assert [u for u in pg.asked if not u.startswith(("file:", "data:"))] == [], "something was fetched"
        assert len([u for u in pg.asked if u.startswith("file:")]) == 1 and pg.evaluate("window.x") is None
        assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"the page scrolls sideways at {w}"
        for paper in ("A4", "Letter"):
            pg.emulate_media(media="print")
            assert len(pypdf.PdfReader(io.BytesIO(pg.pdf(format=paper))).pages) <= 3
        pg.context.close()


def test_a_page_the_person_made_works_alone(A, ask, site, chromium):  # noqa: F811
    st, r = _ask(ask, site, format="html")
    assert st == 200, r
    shutil.rmtree(site)
    pg = _open(chromium, r["path"])
    assert pg.title() == "Inline ran" and pg.evaluate("window.ran") == "</script>1"
    assert pg.evaluate("getComputedStyle(document.body).color") == "rgb(1, 2, 3)"
    assert pg.evaluate("document.querySelector('#logo').naturalWidth") == 40
    pg.context.close()


SPRITE = '<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><symbol id="i" viewBox="0 0 9 9"><rect width="9" height="9" fill="red"/></symbol></svg>'
ALL = "() => [...document.images].map(i => i.naturalWidth).join()"
G = "<div id=g></div>"


@pytest.mark.parametrize("page,js,want", [
    (G + "<script src=app.js></script>", ALL, "60,61"),
    (G + "<script>g.innerHTML = ['green', 'black'].map(n => `<img src=\"img/${n}.png\" onerror=\"this.remove()\">`).join('')</script>", ALL, "60,61"),
    ("<img id=p src=img/green.png onclick=\"p.src = p.src.includes('green.png') ? 'img/black.png' : 'img/green.png'\">", "() => { p.click(); return p.decode().then(() => p.naturalWidth) }", 61),
    ("<img class=lazy data-src=img/green.png><script>onload = () => document.querySelectorAll('.lazy').forEach(i => { i.src = i.dataset.src })</script>", ALL, "60"),
    (G + "<script>fetch('data.json').then(r => r.json()).then(d => { g.innerHTML = '<img src=img/' + d[0].pic + '>' })</script>", ALL, "61"),
    (G + "<script>const i = new Image(); i.onload = () => { const c = document.createElement('canvas').getContext('2d'); c.drawImage(i, 0, 0); g.textContent = c.getImageData(1, 1, 1, 1).data.join() }; i.src = 'img/green.png'</script>",
     "() => g.textContent", "0,150,0,255"),
    (G + "<script>g.style.backgroundImage = 'url(img/green.png)'</script>", "() => getComputedStyle(g).backgroundImage.slice(0, 15)", 'url("data:image'),
    (G + "<script>g.attachShadow({mode: 'open'}).innerHTML = '<img src=\"img/green.png\">'</script>", "() => g.shadowRoot.querySelector('img').naturalWidth", 60),
    (G + "<script type=importmap>{\"imports\": {\"n\": \"./n.js\"}}</script><script type=module>import {v} from 'n'; g.textContent = v</script>", "() => g.textContent", "nine"),
])
def test_what_a_script_shows_is_there_offline(A, ask, site, chromium, page, js, want):  # noqa: F811
    _write(site, {"p.html": "<!doctype html><title>P</title>" + page, "app.js": SHOP, "img/green.png": png(60, 60, (0, 150, 0)), "img/black.png": png(61, 61),
                  "data.json": '[{"pic": "black.png"}]', "n.js": "export const v = 'nine';"})
    st, r = _ask(ask, site, path="p.html", format="html")
    assert st == 200 and r["missing"] == [], r
    shutil.rmtree(site)
    pg = _open(chromium, r["path"])
    assert pg.evaluate(js) == want
    assert [u for u in pg.asked[1:] if u.startswith("http")] == []
    pg.context.close()


@pytest.mark.parametrize("page", ["<svg width=90 height=90><use href='sp.svg#i'></use></svg>",
                                  "<div id=g></div><script>g.innerHTML = '<svg width=90 height=90><use href=\"sp.svg#i\"></use></svg>'</script>"])
def test_a_drawing_taken_from_a_sheet_is_seen(A, ask, site, chromium, page):  # noqa: F811
    from PIL import Image
    _write(site, {"p.html": "<!doctype html><body style='margin:0'>" + page, "sp.svg": SPRITE})
    pg = _open(chromium, _ask(ask, site, path="p.html", format="html")[1]["path"])
    assert Image.open(io.BytesIO(pg.screenshot())).convert("RGB").getpixel((40, 40)) == (255, 0, 0)
    pg.context.close()
