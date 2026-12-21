"""Artifacts, "Make something new": the tiles sat in one row that scrolled sideways, so in a window 1024 px wide or
narrower the "Web page" tile was cut off. The row wraps. A real app; skipped where no Chromium starts."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("mk52"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1440, 900)
        pg.evaluate("() => goPage('artifacts')")
        pg.wait_for_selector(".mkrow .mk")
        yield pg
        b.close()
    app.stop()


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (800, 600), (640, 600), (390, 700)])
def test_every_tile_is_in_sight(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(300)
    got = page.evaluate("""() => { const r = document.querySelector('.mkrow'), b = r.getBoundingClientRect(), c = document.querySelector('#conv');
        return {over: r.scrollWidth - r.clientWidth, page: c.scrollWidth - c.clientWidth,
                cut: [...r.querySelectorAll('.mk')].filter(k => { const q = k.getBoundingClientRect(); return q.right > Math.min(b.right, innerWidth) + 1 || q.left < b.left - 1 || q.bottom > b.bottom + 1; }).map(k => k.textContent.trim())}; }""")
    assert got["over"] <= 0 and got["page"] <= 0 and got["cut"] == [], (width, got)
