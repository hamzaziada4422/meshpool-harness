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


def _fake_chat(page, cid="t-f1"):
    page.evaluate("cid => { openThread(cid, true); }", cid)
    page.wait_for_function("cid => S.cur && S.cur.id === cid && !S.cur.stage", arg=cid, timeout=30000)   # the first poll (404) lands first: see test_ux018._fake_chat
    page.evaluate("""cid => { if (S.cur.pollT) { clearTimeout(S.cur.pollT); clearInterval(S.cur.pollT); }
        S.cur.pollT = null; stopStream(S.cur); S.cur.stage = null; $('#col').replaceChildren(); $('#col').classList.remove('loading'); }""", cid)


def _play(page, evs):
    _fake_chat(page)
    return page.evaluate("""evs => {
        const cur = S.cur; cur.q = evs.map((e, i) => Object.assign({i}, e)); drainQ(cur, true);
        const txt = e => e.textContent.replace(/\\s+/g, ' ').trim();
        return {open: Array.from(document.querySelectorAll('#col > .msg-ai')).map(txt),
                folded: Array.from(document.querySelectorAll('#col details.notedet')).map(txt)}; }""", evs)


def _reply(text, **kw):
    return dict({"type": "assistant", "text": text, "streamed": False, "has_tools": False}, **kw)


FIRST = "Done. I saved Portfolio_Summary.docx. Total value is $3,522,360 for both funds, Alpha Growth $1,924,060 and Beta Income $1,598,300."


def test_a_repeated_first_answer_is_not_shown_twice(page):
    """qa1-006: after the check the chat held two near-identical answers; one answer is shown."""
    got = _play(page, [{"type": "user", "text": "summarise"}, _reply(FIRST), {"type": "review_round", "round": 1},
                       _reply(FIRST.replace("Done. I saved", "I saved")), {"type": "turn_end", "turn": {}}])
    assert len(got["open"]) == 1 and got["folded"] == [], got
    shot(page, "qa1-006_after")


def test_a_first_answer_that_differs_stays_under_a_fold(page):
    got = _play(page, [{"type": "user", "text": "summarise"}, _reply(FIRST), {"type": "review_round", "round": 1},
                       _reply("The file could not be opened as first written, so I rebuilt the table of holdings with three columns and rechecked every total against the statements."),
                       {"type": "turn_end", "turn": {}}])
    assert len(got["open"]) == 1 and len(got["folded"]) == 1 and got["folded"][0].startswith("Draft before meshpool checked it"), got
