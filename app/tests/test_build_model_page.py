"""The notice about a stronger model for decks, and the setting, in the real app. The names and prices of the models are made up."""
import json
import re
import socket
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

MODEL = '''
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.reply({"data": [{"id": "tin-lite"}, {"id": "oak-large"}]})
    def reply(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        d = {"content": "Who is the deck for, and how many slides would you like?"}
        if not body.get("stream"):
            return self.reply({"choices": [{"index": 0, "message": {"role": "assistant", **d}, "finish_reason": "stop"}], "usage": {}})
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for x in ({"delta": {"role": "assistant", **d}}, {"delta": {}, "finish_reason": "stop"}):
            self.wfile.write(b"data: " + json.dumps({"id": "x", "choices": [{"index": 0, **x}]}).encode() + b"\\n\\n")
        self.wfile.write(b"data: [DONE]\\n\\n")
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''
PRICES = {"models": {"tin-lite": {"in": 0.05, "out": 0.2}, "oak-large": {"in": 6, "out": 30}}, "hosts": {}}


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("maker" + request.param)
    (tmp / "model.py").write_text(MODEL)
    (tmp / "prices.json").write_text(json.dumps(PRICES))
    first = tmp / "first"
    first.mkdir()
    (first / "sitecustomize.py").write_text(f"from pathlib import Path\nfrom meshpool_harness.core import usage\nusage._TABLE_FILE = Path({str(tmp / 'prices.json')!r})\n")
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param, "MH_MODEL": "tin-lite"}, pythonpath_first=first,
              mock_script=str(tmp / "model.py"))
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app)
        pg.lang, pg.config = request.param, Path(tmp / "mh" / "meshpool.config")
        yield pg
        b.close()
    app.stop()


def _send(page, text):
    n = page.locator("#col .turnfoot").count()
    page.fill("#input", text)
    page.press("#input", "Enter")
    page.wait_for_function("n => document.querySelectorAll('#col .turnfoot').length > n", arg=n, timeout=60000)


def test_the_notice_its_button_and_the_setting(page):
    _send(page, "Make a deck on the water cycle, 6 slides")
    line = page.locator("#col .note", has=page.locator("[data-set]"))
    assert line.count() == 1
    said = line.inner_text()
    assert "Tin Lite" in said and "Oak Large" in said and "{" not in said and "—" not in said
    assert re.search("[\u0600-\u06ff]", said) if page.lang == "ar" else "counts from the next build" in said
    _send(page, "Make a deck on the rain, 6 slides")
    assert line.count() == 1                                                   # once on this computer

    line.locator("[data-set]").click()                                         # the way to Settings ends at the setting itself
    field = page.locator("#ad_MH_BUILD_MODEL")
    field.wait_for(timeout=10000)
    assert field.input_value() == "" and field.evaluate("e => e === document.activeElement")
    box = field.bounding_box()
    assert 0 < box["y"] < 860 - box["height"]
    page.keyboard.press("Escape")

    line.locator("[data-use]").click()
    page.wait_for_function("() => !document.querySelector('#col .note [data-use]')", timeout=10000)
    assert "MH_BUILD_MODEL=oak-large" in page.config.read_text().replace('"', "")
    now = page.locator("#col .note", has_text="Oak Large").first.inner_text()
    assert "Tin Lite" not in now and (page.lang == "ar" or "from the next build on" in now)
    page.reload()                                                              # the chat opened again says what is chosen, with nothing to press
    again = page.locator("#col .note", has_text="Oak Large").first
    again.wait_for(timeout=30000)
    assert again.inner_text() == now and again.locator("button").count() == 0
    assert not page.errors
