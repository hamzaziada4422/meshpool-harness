"""The line about searches that rest, in the real app: a real chat whose model searches three times while every engine rests."""
import json
import re
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from f1_support import App, new_page, sync_api

from meshpool_harness import web as W
from meshpool_harness import web_store as S

MODEL = '''
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.reply({"data": [{"id": "stand-in"}]})
    def reply(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        names = [t["function"]["name"] for t in body.get("tools") or []]
        done = sum(m["role"] == "tool" for m in body.get("messages", []))
        search = next((n for n in names if n in ("web_search", "web_research")), "")
        if search and done < 3:
            d = {"tool_calls": [{"index": 0, "id": f"c{done}", "type": "function", "function": {"name": search, "arguments": json.dumps({"query" if search == "web_search" else "question": f"edita foods results {done}"})}}]}; why = "tool_calls"
        else:
            d = {"content": "I could not search the web, so this is from what I know."}; why = "stop"
        if not body.get("stream"):
            return self.reply({"choices": [{"index": 0, "message": {"role": "assistant", **d}, "finish_reason": why}], "usage": {}})
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for x in ({"delta": {"role": "assistant", **d}}, {"delta": {}, "finish_reason": why}):
            self.wfile.write(b"data: " + json.dumps({"id": "x", "choices": [{"index": 0, **x}]}).encode() + b"\\n\\n")
        self.wfile.write(b"data: [DONE]\\n\\n")
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["en", "ar"])
def page(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("rest" + request.param)
    (tmp / "model.py").write_text(MODEL)
    with pytest.MonkeyPatch.context() as mp:                              # the app's own store, before the app starts
        mp.setenv("MESHPOOL_HOME", str(tmp / "mh"))
        for n in W.ENGINES:
            S.trip(n, True, 3600 if n in W.HOSTED else 0)
        until = min(r["until"] for r in S.resting())
    app = App(tmp, _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param}, mock_script=str(tmp / "model.py"))
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.close()
        ctx = b.new_context(viewport={"width": 1280, "height": 860}, timezone_id="Africa/Cairo", locale="en-GB")
        pg = ctx.new_page()
        pg.add_init_script("try { localStorage.setItem('mp_onbDone', '1'); } catch (e) {}")
        pg.goto(app.base + "/")
        pg.wait_for_selector("#newThread", timeout=30000)
        pg.lang, pg.until = request.param, until
        yield pg
        b.close()
    app.stop()


def _clock(page, until):
    return datetime.fromtimestamp(until, ZoneInfo("Africa/Cairo")).strftime("%-H:%M" if page.lang == "en" else "%-I:%M")


def test_the_real_chat_says_it_once_with_the_time_and_the_way_to_settings(page):
    page.fill("#input", "What did Edita Foods report?")
    page.press("#input", "Enter")
    line = page.locator("#col .note", has=page.locator("button.linkbtn")).filter(has_text=_clock(page, page.until))
    line.first.wait_for(timeout=60000)
    page.locator("#col .turnfoot").first.wait_for(timeout=60000)
    assert line.count() == 1
    said = line.first.inner_text()
    assert re.search("[\u0600-\u06ff]", said) if page.lang == "ar" else "search key in Settings" in said
    assert "Exa" in said and "metasearch" not in said and "{" not in said
    line.first.locator("button").click()
    page.wait_for_selector("[data-wk=TAVILY_API_KEY]", timeout=10000)
    page.keyboard.press("Escape")


SHOW = """ev => { clearTimeout(S.cur?.pollT); S.cur = {id: "x1", total: 1, next: 0, log: [], tools: {}, turn: 0, outs: {}, view: {id: "x1", state: "idle"}};
  $("#col").innerHTML = ""; applyEv({type: "search_rest", i: 1, ...ev}); const n = $("#col .note"); return [n.textContent, $$("button", n).length]; }"""


def test_another_day_a_time_that_is_over_and_a_key_that_did_not_help(page):
    now = time.time()
    far = page.evaluate(SHOW, {"names": ["Exa"], "until": now + 86400 * 2, "key": False})[0]
    assert datetime.fromtimestamp(now + 86400 * 2, ZoneInfo("Africa/Cairo")).strftime("%-d") in far and _clock(page, now + 86400 * 2) in far
    for hour in (0, 3, 12, 21):                                            # whatever the time at which this runs
        day = datetime.fromtimestamp(now + 86400 * 3, ZoneInfo("Africa/Cairo")).replace(hour=hour, minute=6).timestamp()
        assert _clock(page, day) in page.evaluate(SHOW, {"names": ["Exa"], "until": day, "key": False})[0]
    old, buttons = page.evaluate(SHOW, {"names": ["Exa", "Bing"], "until": now - 600, "key": False})
    assert buttons == 0 and _clock(page, now - 600) in old
    keyed = page.evaluate(SHOW, {"names": list(W.ENGINES), "until": now + 60, "key": True})[0]
    assert str(len(W.ENGINES) - 3) in keyed
    if page.lang == "en":
        assert "was resting" in old and "avoids" not in keyed
