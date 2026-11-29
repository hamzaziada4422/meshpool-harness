"""The in-app sign-in browser starts the app's full Chromium, hidden, and never asks for Playwright's headless shell or
tells anyone to run "playwright install" (audit 0.0.21, B7).

The audit's app.log: "The in-app browser could not start (Could not start a browser: BrowserType.launch_persistent_
context: Executable doesn't exist at .../vendor/browsers/chromium_headless_shell-1255/... playwright install); opening
the sign-in page in the system browser." The app ships only the full Chromium (vendor/browsers/chromium-1255)."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness import browser_use as BU

SHELL_ERROR = (
    "BrowserType.launch_persistent_context: Executable doesn't exist at /Applications/Meshpool.app/Contents/Resources/"
    "app/vendor/browsers/chromium_headless_shell-1255/chrome-headless-shell-mac-arm64/chrome-headless-shell\n"
    "╔════════════════════════════════════════════════════════════╗\n"
    "║ Looks like Playwright was just installed or updated.       ║\n"
    "║ Please run the following command to download new browsers: ║\n"
    "║                                                            ║\n"
    "║     playwright install                                     ║\n"
    "╚════════════════════════════════════════════════════════════╝")
MAC = "chromium-1255/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"


class _PW:
    """Playwright with the app's layout: a hidden launch that names neither a program nor a channel wants the
    headless shell, which is not there."""

    def __init__(self, fail_exe: str = ""):
        self.calls = []
        self.chromium = self
        self.fail_exe = fail_exe

    def launch_persistent_context(self, prof, **kw):
        self.calls.append(dict(kw, prof=prof))
        if kw.get("headless") and not kw.get("channel") and not kw.get("executable_path"):
            raise RuntimeError(SHELL_ERROR)
        if self.fail_exe:
            raise RuntimeError(self.fail_exe)
        return SimpleNamespace(set_default_timeout=lambda *_: None, pages=[], on=lambda *a: None)


@pytest.fixture
def app_chromium(tmp_path, monkeypatch):
    exe = tmp_path / "Meshpool.app" / "Contents" / "Resources" / "app" / "vendor" / "browsers" / MAC
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    for k in ("MH_CHROMIUM_PATH", "MH_TEST_CHROMIUM", "MH_BROWSER_CHANNEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(BU, "chromium_programs", lambda *a, **k: [str(exe)])
    monkeypatch.setattr(BU, "_bundled_browsers", lambda: str(exe.parents[len(Path(MAC).parts) - 1]))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    return exe


def test_the_signin_browser_starts_the_apps_full_chromium_hidden(app_chromium):
    from meshpool_harness.agent import browser_mcp_server as BS
    b = BS.Browser(profile="signin")
    b.pw = _PW()
    b._launch_meshpool(True, own=True)
    call = b.pw.calls[-1]
    assert call["executable_path"] == str(app_chromium) and call["headless"] is True
    assert "headless_shell" not in str(call) and call["prof"].endswith("signin")


def test_an_error_that_mentions_a_channel_never_falls_back_to_the_headless_shell(app_chromium):
    """Only Playwright's own "unsupported channel" error means an old Playwright whose default is the full browser.
    Any other failure stops with meshpool's own message."""
    from meshpool_harness.agent import browser_mcp_server as BS
    b = BS.Browser(profile="signin")
    b.pw = _PW(fail_exe="Target page, context or browser has been closed (channel closed)")
    with pytest.raises(BS.ToolFailed) as e:
        b._launch_meshpool(True, own=True)
    assert all(c.get("executable_path") or c.get("channel") for c in b.pw.calls), b.pw.calls
    assert "playwright install" not in str(e.value).lower() and "headless_shell" not in str(e.value)


def test_playwrights_install_advice_never_reaches_people(monkeypatch):
    monkeypatch.setattr(BU, "_bundled_browsers", lambda: "/Applications/Meshpool.app/Contents/Resources/app/vendor/browsers")
    text = BU.plain_error(RuntimeError(SHELL_ERROR))
    assert "playwright install" not in text.lower() and "Looks like Playwright" not in text
    assert text.startswith("Executable doesn't exist")
    assert "playwright install" not in BU.plain_error("run: python -m playwright install chromium").lower()
    assert "reinstall meshpool" in BU.plain_error("Please run playwright install")
    monkeypatch.setattr(BU, "_bundled_browsers", lambda: "")
    assert "meshpool install-browser" in BU.plain_error("Please run playwright install")
    assert "playwright install" not in BU._why(RuntimeError("playwright install --with-deps chromium")).lower()


def test_the_signin_panel_and_app_log_get_the_plain_message(monkeypatch, capsys):
    from meshpool_harness.ui import browser_api as BA
    from meshpool_harness.ui import server as S

    class _B:
        def run(self, fn, timeout=0):
            raise RuntimeError(SHELL_ERROR)
        ensure = None
    monkeypatch.setattr(BA, "_signin", lambda: (_B(), None))
    with pytest.raises(RuntimeError):
        BA.open_signin("https://example.com/login")
    assert "playwright install" not in BA._S["error"].lower() and BA._S["error"]
    import urllib.parse
    code, body = BA.handle("POST", urllib.parse.urlparse("/api/browser/open"), b'{"url": "https://example.com/"}')
    assert code == 400 and "playwright install" not in body["error"].lower()
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: True)
    assert S._open_web("https://example.com/login") is False
    assert "playwright install" not in capsys.readouterr().out.lower()
    BA._S["error"] = ""


def test_an_old_playwright_without_the_channel_name_still_uses_its_default(monkeypatch):
    monkeypatch.setattr(BU, "chromium_programs", lambda *a, **k: [])
    for k in ("MH_CHROMIUM_PATH", "MH_TEST_CHROMIUM"):
        monkeypatch.delenv(k, raising=False)
    calls = []

    def launch(**kw):
        calls.append(kw)
        if kw.get("channel"):
            raise RuntimeError('Unsupported chromium channel "chromium"')
        return "browser"
    assert BU.launch_chromium(SimpleNamespace(chromium=SimpleNamespace(launch=launch))) == "browser"
    assert calls == [{"headless": True, "channel": "chromium"}, {"headless": True}]
