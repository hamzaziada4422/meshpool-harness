"""Send now is off while the message box is empty. Typing during a task switched the button on; sending with Enter then
emptied the box without switching it off, so it stayed lit over an empty box until something else redrew the bar.
A real app on the mock model; skipped where no Chromium starts."""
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
    app = App(tmp_path_factory.mktemp("sendnow52"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        yield pg
        b.close()
    app.stop()


def test_send_now_goes_off_when_a_message_is_sent_during_a_task(page):
    page.fill("#input", "long task please")
    page.keyboard.press("Enter")
    page.wait_for_selector("#intrBtn", state="attached", timeout=30000)      # out of sight while it is off
    page.wait_for_timeout(1500)
    off = "document.querySelector('#intrBtn').disabled"
    assert page.evaluate(off)
    page.fill("#input", "also mention the color blue")
    assert not page.evaluate(off)                      # there is something to send
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    assert page.evaluate("document.querySelector('#input').value") == ""
    assert page.evaluate("S.cur.view.state") == "working"
    assert page.evaluate(off)
