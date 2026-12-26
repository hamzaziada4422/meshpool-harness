"""Settings, Appearance, Text size: every text follows it (0.0.54). It set the size of the page's body only, which one text in ten
takes its size from: "Large" looked the same as "Normal"."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

SIZES = """() => [...document.querySelectorAll('body *')].filter(e => e.offsetParent && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
  .map(e => [e.tagName + '.' + e.className, parseFloat(getComputedStyle(e).fontSize)])"""


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    ports = []
    for _ in range(2):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
    app = App(tmp_path_factory.mktemp("size"), *ports)
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1200, 800)
        yield pg
        b.close()
    app.stop()


@pytest.mark.parametrize("where", ["newThread()", "goPage('plugins')", "goPage('memory')", "openSettings('look')"])
def test_large_is_larger_and_small_is_smaller_everywhere(page, where):
    page.evaluate("() => { store('size', 'normal'); applyAppearance(); document.querySelector('.scrim .mclose')?.click(); }")
    page.evaluate(f"() => {{ {where}; }}")
    page.wait_for_timeout(900)
    normal = page.evaluate(SIZES)
    assert len(normal) > 10
    for size, sign in (("large", 1), ("small", -1)):
        page.evaluate("z => { store('size', z); applyAppearance(); }", size)
        page.wait_for_timeout(100)
        now = page.evaluate(SIZES)
        still = [a for a, b in zip(normal, now) if (b[1] - a[1]) * sign <= 0]
        assert len(now) == len(normal) and len(still) <= len(normal) * 0.05, (size, still[:12])
        assert min(b[1] for b in now) >= 12, "never too small to read"
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("() => { store('size', 'normal'); applyAppearance(); }")
    assert page.evaluate(SIZES) == normal
