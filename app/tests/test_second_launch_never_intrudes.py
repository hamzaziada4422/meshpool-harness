"""A second launch of the app (a script, a bench run, a tool) must not open a browser copy of the app, raise the
window or switch Spaces; only a person's launch brings the running window forward."""
import json
import threading
import urllib.request

import pytest

from meshpool_harness.ui import desktop as D
from meshpool_harness.ui import server as SV


@pytest.fixture
def httpd():
    h = SV._Server(("127.0.0.1", 0), SV.Handler)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    yield h
    h.shutdown()
    h.server_close()


def _show(h, body):
    req = urllib.request.Request(f"http://127.0.0.1:{h.server_address[1]}/show", data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def test_background_launch_does_not_raise_or_open_anything(httpd, monkeypatch):
    import webbrowser
    opened, raised = [], []
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: opened.append(a) or True)
    monkeypatch.setattr(SV, "ON_SHOW", [lambda: raised.append(1) or True])
    assert _show(httpd, {"background": True})["ok"]
    assert opened == [] and raised == []


def test_native_app_without_a_window_object_never_opens_a_browser_copy(httpd, monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: opened.append(a) or True)
    monkeypatch.setattr(SV, "ON_SHOW", [lambda: False])          # window on another Space / mid-creation: no report
    monkeypatch.setattr(SV, "DESKTOP", True)
    monkeypatch.setattr(SV, "NATIVE", [True])
    assert _show(httpd, {})["native"] is True
    assert opened == []


def test_script_started_copy_is_background(monkeypatch):
    monkeypatch.delenv("MH_BACKGROUND_LAUNCH", raising=False)
    monkeypatch.setattr(D.os, "getppid", lambda: 4242)
    monkeypatch.setattr(D.sys.stdin, "isatty", lambda: False, raising=False)
    assert D._background_launch()
    monkeypatch.setattr(D.os, "getppid", lambda: 1)               # launchd: a click in Finder or the Dock
    assert not D._background_launch()
    monkeypatch.setenv("MH_BACKGROUND_LAUNCH", "1")
    assert D._background_launch()
