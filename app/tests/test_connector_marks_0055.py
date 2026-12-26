"""Connector marks (0.0.55). In 0.0.54, 30 of the 67 services showed two letters where their logo belongs, among them
every finance vendor. Each card now carries the service's own mark: a one-colour drawing from Simple Icons, or a file
taken from the service's own site (sources in THIRD_PARTY_NOTICES.md). A file from outside is untrusted: it is small,
holds nothing that runs or loads, and is served as an image only.
A real app (no model) driven by Playwright; the browser part is skipped where no Chromium starts."""
from __future__ import annotations

import json
import re
import socket
import struct
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api
from meshpool_harness import mcp_apps as CN

BRAND = Path(CN.__file__).parent / "ui" / "brand"
ICONS = json.loads((BRAND / "connectors.json").read_text(encoding="utf-8"))["icons"]
CARDS = CN.CATALOG + CN.LOCAL
FILES = {k: v["file"] for k, v in ICONS.items() if v.get("file")}


def test_every_card_has_a_mark():
    assert [c["id"] for c in CARDS if c["id"] not in ICONS] == []
    for cid, ic in ICONS.items():
        assert re.fullmatch(r"[0-9A-Fa-f]{6}", ic["hex"]), cid
        assert bool(ic.get("path")) != bool(ic.get("file")), cid
        assert 40 <= ic.get("w", 0 if ic.get("file") else 56) <= 100, cid


def test_the_files_are_there_small_and_noted():
    there = {p.name for p in (BRAND / "connectors").iterdir()}
    assert there == set(FILES.values())
    notices = (Path(CN.__file__).parents[2] / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for name in there:
        assert (BRAND / "connectors" / name).stat().st_size <= 20_000, name
        assert f"| `{name}` |" in notices, name


def test_a_mark_holds_nothing_that_runs_or_loads():
    for name in FILES.values():
        raw = (BRAND / "connectors" / name).read_bytes()
        if name.endswith(".svg"):
            t = raw.decode("utf-8")
            assert t.startswith("<svg") and "viewBox" in t, name
            assert not re.search(r"<(script|foreignObject|image|use|iframe|a|animate\w*|set|text)\b|\son\w+\s*=|javascript:|"
                                 r"(href|src)\s*=|@import|<!|<\?|url\((?!['\"]?#)", t, re.I), name
        else:
            assert raw[:8] == b"\x89PNG\r\n\x1a\n", name
            assert max(struct.unpack(">II", raw[16:24])) >= 64, name      # sharp at 200% on a 36 px tile


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("marks55"), _free_port(), None, base_url="http://127.0.0.1:9/v1")
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.app = app
        yield pg
        b.close()
    app.stop()


# every tile in a list: the connector, whether it falls back to letters, and whether its picture really loaded
TILES = """sel => [...document.querySelectorAll(sel)].map(li => { const t = li.querySelector('.clogo'), i = t.querySelector('img');
  return [li.dataset.id || li.dataset.conn, t.classList.contains('mono'), i ? i.complete && i.naturalWidth > 0 : !!t.querySelector('path'), t.innerHTML]; })"""


def _tiles(pg, sel):
    pg.wait_for_selector(sel + " .clogo:not(.mono)", timeout=20000)
    pg.wait_for_load_state("networkidle")
    got = {i: (mono, drawn, html) for i, mono, drawn, html in pg.evaluate(TILES, sel)}
    assert [i for i, (mono, drawn, _) in got.items() if mono or not drawn] == []
    return got


def test_settings_and_plugins_draw_the_same_mark(page):
    page.evaluate("() => openSettings('connectors')")
    a = _tiles(page, "#cnl > li")
    assert set(a) >= {c["id"] for c in CARDS}
    page.evaluate("() => { closeSettings(); G.plg = null; G.q.plugins = ''; G.tab.plugins = 'connectors'; goPage('plugins'); }")
    b = _tiles(page, ".pcard[data-conn]")
    assert {i: t[2] for i, t in b.items()} == {i: a[i][2] for i in b}
    assert not page.errors


def test_the_sign_in_panel_names_the_service(page):
    page.evaluate("() => showSignIn({id: 'factset', name: 'FactSet'})")
    page.wait_for_selector("#bWho .clogo img")
    assert page.locator("#bWho").inner_text().strip() == "FactSet"
    page.evaluate("() => { togglePanel('browser'); showSignIn(); }")       # a sign-in that is not a connector's
    assert page.locator("#bDone").count() == 1 and page.locator("#bWho").count() == 0
    page.evaluate("() => togglePanel('browser')")
    assert not page.errors


def test_an_app_the_person_added_keeps_its_letters(page):
    html = page.evaluate("() => connLogo({id: 'x-mine', name: 'مكتب Desk'}, 'plogo')")
    assert 'class="clogo plogo mono"' in html and ">مك<" in html


def test_a_mark_is_served_as_an_image_only(page):
    with urllib.request.urlopen(page.app.base + "/brand/connectors/factset.svg", timeout=20) as r:
        assert r.headers["Content-Type"] == "image/svg+xml"
        assert "default-src 'none'" in r.headers["Content-Security-Policy"] and "sandbox" in r.headers["Content-Security-Policy"]
    for bad in ("/brand/connectors/nothing.svg", "/brand/connectors/..%2fconnectors.json", "/brand/connectors/"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(page.app.base + bad, timeout=20)
        assert e.value.code in (403, 404), bad
