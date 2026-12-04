"""qa1-001 and friends: chat flow findings from the first QA pass (ports 9020 and 9021)."""
from __future__ import annotations

import struct
import time
import zlib

import pytest

from f1_support import App, new_page, shot, sync_api

PORT_UI, PORT_MOCK = 9020, 9021


def _png() -> bytes:
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * 64 for _ in range(64))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@pytest.fixture(scope="module")
def chat_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("f1chat")
    site = tmp / "site"
    site.mkdir()
    # reading a scan is slow in real life: make it slow here, so the test sees what the user sees
    (site / "sitecustomize.py").write_text(
        "import time\nfrom meshpool_harness import ocr\n_o = ocr.read_image\n"
        "def _slow(b, *a, **k):\n    time.sleep(7)\n    return _o(b, *a, **k)\nocr.read_image = _slow\n")
    app = App(tmp, PORT_UI, PORT_MOCK, pythonpath_first=site)
    yield app
    app.stop()


@pytest.fixture()
def page(chat_app):
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, chat_app)
        yield pg
        b.close()


def test_message_with_an_image_shows_at_once(page, tmp_path):
    """qa1-001: reading a scan took 10 s and the user's own message did not show until it was done."""
    png = tmp_path / "scan.png"
    png.write_bytes(_png())
    page.set_input_files("#fileIn", [str(png)])
    page.wait_for_timeout(800)
    page.fill("#input", "Extract the net income for 2025 and 2024.")
    t = time.time()
    page.keyboard.press("Enter")
    page.wait_for_function("() => [...document.querySelectorAll('.msg-user')].some(m => m.textContent.includes('Extract the net income'))", timeout=4000)
    assert time.time() - t < 4
    shot(page, "qa1-001_after")
    assert "scan.png" in page.locator(".msg-user").first.inner_text()      # the attachment chip
    assert page.locator(".msg-user").count() == 1                           # the later event joins it: no second bubble
    page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.state === 'idle'", timeout=90000)
    assert page.locator(".msg-user").count() == 1
